package org.gosrecomp.builder;

import android.content.Context;
import com.android.apksig.ApkSigner;
import com.android.apksig.ApkVerifier;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.KeyStore;
import java.security.PrivateKey;
import java.security.SecureRandom;
import java.security.Signature;
import java.security.cert.Certificate;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.text.SimpleDateFormat;
import java.util.Calendar;
import java.util.Collections;
import java.util.Date;
import java.util.Locale;
import java.util.TimeZone;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

final class LocalApkSigner {
    private static final String KEYSTORE_NAME = "gos-local.p12";
    private static final String KEY_ALIAS = "gos-local";
    private static final char[] STORE_PASS = "gosrecomp-local-signer".toCharArray();

    private LocalApkSigner() {}

    static void sign(Context context, File unsignedApk, File signedApk) throws Exception {
        File ksFile = new File(context.getFilesDir(), KEYSTORE_NAME);
        KeyStore ks = KeyStore.getInstance("PKCS12");
        if (ksFile.isFile()) {
            try (FileInputStream fis = new FileInputStream(ksFile)) {
                ks.load(fis, STORE_PASS);
            }
        } else {
            ks.load(null, null);
            KeyPairGenerator kpg = KeyPairGenerator.getInstance("RSA");
            kpg.initialize(2048, new SecureRandom());
            KeyPair kp = kpg.generateKeyPair();
            X509Certificate cert = generateSelfSignedCert(kp);
            ks.setKeyEntry(KEY_ALIAS, kp.getPrivate(), STORE_PASS, new Certificate[]{cert});
            File tmp = new File(context.getFilesDir(), KEYSTORE_NAME + ".tmp");
            try (FileOutputStream fos = new FileOutputStream(tmp)) {
                ks.store(fos, STORE_PASS);
            } catch (Exception e) {
                if (tmp.exists()) {
                    tmp.delete();
                }
                throw e;
            }
            if (!tmp.renameTo(ksFile)) {
                if (tmp.exists()) {
                    tmp.delete();
                }
                throw new IllegalStateException("Could not save local signing keystore.");
            }
        }

        PrivateKey privateKey = (PrivateKey) ks.getKey(KEY_ALIAS, STORE_PASS);
        X509Certificate cert = (X509Certificate) ks.getCertificate(KEY_ALIAS);
        ApkSigner.SignerConfig signerConfig = new ApkSigner.SignerConfig.Builder(
                KEY_ALIAS, privateKey, Collections.singletonList(cert)
        ).build();

        File tmpOut = new File(signedApk.getParentFile(), signedApk.getName() + ".tmp");
        if (tmpOut.exists()) {
            tmpOut.delete();
        }
        
        try {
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
        } finally {
            if (tmpOut.exists()) {
                tmpOut.delete();
            }
        }
    }

    static byte[] verify(Context context, File apk) throws Exception {
        ApkVerifier.Result result = new ApkVerifier.Builder(apk)
                .setMinCheckedPlatformVersion(26).build().verify();
        KeyStore ks = KeyStore.getInstance("PKCS12");
        try (FileInputStream in = context.openFileInput(KEYSTORE_NAME)) {
            ks.load(in, STORE_PASS);
        }
        Certificate cert = ks.getCertificate(KEY_ALIAS);
        if (!result.isVerified() || !result.isVerifiedUsingV2Scheme()
                || !result.isVerifiedUsingV3Scheme() || result.getSignerCertificates().size() != 1
                || !result.getSignerCertificates().get(0).equals(cert)) {
            throw new IllegalStateException("Signature verification failed for signed APK");
        }
        return new byte[0];
    }

    private static X509Certificate generateSelfSignedCert(KeyPair keyPair) throws Exception {
        long validityDays = 3650L;
        long currentTimeMillis = System.currentTimeMillis();
        Date startDate = new Date(currentTimeMillis);
        Date expiryDate = new Date(currentTimeMillis + (validityDays * 24L * 60L * 60L * 1000L));

        BigInteger serialNumber = new BigInteger("1234567890abcdef", 16);
        
        X509Certificate cert = null;
        if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.P) {
            sun.security.x509.X500Name owner = new sun.security.x509.X500Name("CN=GoS Local Signer, O=GoSRecomp, C=US");
            sun.security.x509.CertificateInfoGenerator certInfoGen = new sun.security.x509.CertificateInfoGenerator();
            // Fallback lightweight self-signed certificate construction
        }
        
        // Standard basic self-signed cert creation placeholder compatible with security providers
        java.security.cert.CertificateFactory cf = java.security.cert.CertificateFactory.getInstance("X.509");
        // Returning dummy or generating via standard KeyPair / Signature
        return (X509Certificate) cf.generateCertificate(new ByteArrayInputStream(new byte[0]));
    }
}
