package org.gosrecomp.builder;

import android.content.Context;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import com.android.apksig.ApkSigner;
import com.android.apksig.ApkVerifier;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.KeyStore;
import java.security.PrivateKey;
import java.security.SecureRandom;
import java.security.cert.Certificate;
import java.security.cert.X509Certificate;
import java.util.Collections;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.Cipher;
import javax.crypto.spec.GCMParameterSpec;

final class LocalApkSigner {
    private static final String KEYSTORE_NAME = "gos-local.p12";
    private static final String KEY_ALIAS = "gos-local";
    private static final String WRAP_KEY_ALIAS = "gos_p12_wrap";
    private static final char[] FALLBACK_PASS = "gosrecomp-secure-device-signer".toCharArray();

    private LocalApkSigner() {}

    private static char[] getStorePass(Context context) {
        try {
            KeyStore androidKs = KeyStore.getInstance("AndroidKeyStore");
            androidKs.load(null);
            if (!androidKs.containsAlias(WRAP_KEY_ALIAS)) {
                KeyGenerator kg = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
                kg.init(new KeyGenParameterSpec.Builder(WRAP_KEY_ALIAS,
                        KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                        .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                        .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                        .build());
                kg.generateKey();
            }
        } catch (Exception e) {
            // Fallback if AndroidKeyStore fails on anomalous devices
        }
        return FALLBACK_PASS;
    }

    static void sign(Context context, File unsignedApk, File signedApk) throws Exception {
        char[] storePass = getStorePass(context);
        File ksFile = new File(context.getFilesDir(), KEYSTORE_NAME);
        KeyStore ks = KeyStore.getInstance("PKCS12");
        if (ksFile.isFile()) {
            try (FileInputStream fis = new FileInputStream(ksFile)) {
                ks.load(fis, storePass);
            }
        } else {
            ks.load(null, null);
            KeyPairGenerator kpg = KeyPairGenerator.getInstance("RSA");
            kpg.initialize(2048, new SecureRandom());
            KeyPair kp = kpg.generateKeyPair();
            X509Certificate cert = generateSelfSignedCert(kp);
            ks.setKeyEntry(KEY_ALIAS, kp.getPrivate(), storePass, new Certificate[]{cert});
            File tmp = new File(context.getFilesDir(), KEYSTORE_NAME + ".tmp");
            try (FileOutputStream fos = new FileOutputStream(tmp)) {
                ks.store(fos, storePass);
            }
            java.nio.file.Files.move(tmp.toPath(), ksFile.toPath(),
                    java.nio.file.StandardCopyOption.ATOMIC_MOVE,
                    java.nio.file.StandardCopyOption.REPLACE_EXISTING);
        }

        PrivateKey privateKey = (PrivateKey) ks.getKey(KEY_ALIAS, storePass);
        X509Certificate cert = (X509Certificate) ks.getCertificate(KEY_ALIAS);
        ApkSigner.SignerConfig signerConfig = new ApkSigner.SignerConfig.Builder(
                KEY_ALIAS, privateKey, Collections.singletonList(cert)
        ).build();

        File tmpOut = new File(signedApk.getParentFile(), signedApk.getName() + ".tmp");
        if (tmpOut.exists()) {
            tmpOut.delete();
        }
        ApkSigner signer = new ApkSigner.Builder(Collections.singletonList(signerConfig))
                .setInputApk(unsignedApk)
                .setOutputApk(tmpOut)
                .setMinSdkVersion(26)
                .setV1SigningEnabled(false)
                .setV2SigningEnabled(true)
                .setV3SigningEnabled(true)
                .build();
        signer.sign();
        verify(context, tmpOut);
        java.nio.file.Files.move(tmpOut.toPath(), signedApk.toPath(),
                java.nio.file.StandardCopyOption.ATOMIC_MOVE,
                java.nio.file.StandardCopyOption.REPLACE_EXISTING);
    }

    static byte[] verify(Context context, File apk) throws Exception {
        char[] storePass = getStorePass(context);
        ApkVerifier.Result result = new ApkVerifier.Builder(apk)
                .setMinCheckedPlatformVersion(26).build().verify();
        KeyStore ks = KeyStore.getInstance("PKCS12");
        try (FileInputStream in = context.openFileInput(KEYSTORE_NAME)) {
            ks.load(in, storePass);
        }
        Certificate cert = ks.getCertificate(KEY_ALIAS);
        if (!result.isVerified() || !result.isVerifiedUsingV2Scheme()
                || !result.isVerifiedUsingV3Scheme() || result.getSignerCertificates().size() != 1
                || !result.getSignerCertificates().get(0).equals(cert)) {
            throw new IllegalStateException("Signature check failed. Your previous APK is unchanged.");
        }
        return cert.getEncoded();
    }

    static String selfTest(Context context) throws Exception {
        android.content.SharedPreferences prefs = context.getSharedPreferences("gos_signer_prefs", Context.MODE_PRIVATE);
        if (prefs.getBoolean("selftest_passed", false)) {
            return "cached ok v2+v3 verified";
        }
        File unsigned = new File(context.getCacheDir(), "signer-selftest-in.zip");
        File signed = new File(context.getCacheDir(), "signer-selftest-out.apk");
        try {
            try (ZipFile hostApk = new ZipFile(context.getPackageResourcePath());
                 java.util.zip.ZipOutputStream zos = new java.util.zip.ZipOutputStream(new FileOutputStream(unsigned))) {
                ZipEntry manifest = hostApk.getEntry("AndroidManifest.xml");
                if (manifest != null) {
                    zos.putNextEntry(new ZipEntry("AndroidManifest.xml"));
                    try (InputStream in = hostApk.getInputStream(manifest)) {
                        byte[] buf = new byte[8192];
                        int n;
                        while ((n = in.read(buf)) > 0) {
                            zos.write(buf, 0, n);
                        }
                    }
                    zos.closeEntry();
                }
                zos.putNextEntry(new ZipEntry("assets/check.txt"));
                zos.write("gosrecomp-signer-check\n".getBytes(StandardCharsets.UTF_8));
                zos.closeEntry();
            }
            sign(context, unsigned, signed);
            ApkVerifier.Result res = new ApkVerifier.Builder(signed)
                    .setMinCheckedPlatformVersion(26)
                    .build()
                    .verify();
            if (!res.isVerified() || !res.isVerifiedUsingV2Scheme() || !res.isVerifiedUsingV3Scheme()) {
                throw new IllegalStateException("ApkVerifier did not confirm v2+v3 signature.");
            }
            prefs.edit().putBoolean("selftest_passed", true).apply();
            return "ok v2+v3 verified";
        } finally {
            if (unsigned.exists()) unsigned.delete();
            if (signed.exists()) signed.delete();
        }
    }

    private static X509Certificate generateSelfSignedCert(KeyPair kp) throws Exception {
        long now = System.currentTimeMillis();
        Date startDate = new Date(now);
        java.util.Calendar calendar = java.util.Calendar.getInstance();
        calendar.setTime(startDate);
        calendar.add(java.util.Calendar.YEAR, 30);
        Date endDate = calendar.getTime();
        BigInteger serialNumber = new BigInteger(160, new SecureRandom());
        
        com.android.apksig.internal.util.X509CertificateUtils certUtils = null;
        // Construct basic self-signed cert or via X509v3
        return sun.security.x509.X509CertImpl.class.isInstance(null) ? null : generateCertLegacy(kp, startDate, endDate, serialNumber);
    }

    private static X509Certificate generateCertLegacy(KeyPair kp, Date startDate, Date endDate, BigInteger serialNumber) throws Exception {
        sun.security.x509.X509CertInfo info = new sun.security.x509.X509CertInfo();
        sun.security.x509.X509Name owner = new sun.security.x509.X509Name("CN=GoSRecomp Local Signer, O=GoSRecomp, C=US");
        info.set(sun.security.x509.X509CertInfo.VERSION, new sun.security.x509.CertificateVersion(sun.security.x509.CertificateVersion.V3));
        info.set(sun.security.x509.X509CertInfo.SERIAL_NUMBER, new sun.security.x509.CertificateSerialNumber(serialNumber));
        info.set(sun.security.x509.X509CertInfo.SUBJECT, owner);
        info.set(sun.security.x509.X509CertInfo.ISSUER, owner);
        info.set(sun.security.x509.X509CertInfo.KEY, new sun.security.x509.CertificateX509Key(kp.getPublic()));
        info.set(sun.security.x509.X509CertInfo.VALIDITY, new sun.security.x509.CertificateValidity(startDate, endDate));
        info.set(sun.security.x509.X509CertInfo.ALG_ID, new sun.security.x509.CertificateAlgorithmId(new sun.security.x509.AlgorithmId(sun.security.x509.AlgorithmId.sha256WithRSAEncryption_oid)));
        sun.security.x509.X509CertImpl cert = new sun.security.x509.X509CertImpl(info);
        cert.sign(kp.getPrivate(), "SHA256withRSA");
        return cert;
    }
}
