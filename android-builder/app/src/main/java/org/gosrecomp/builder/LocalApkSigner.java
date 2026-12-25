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
            try {
                try (FileOutputStream fos = new FileOutputStream(tmp)) {
                    ks.store(fos, STORE_PASS);
                }
                if (!tmp.renameTo(ksFile)) {
                    throw new IllegalStateException("Could not save local signing keystore.");
                }
            } finally {
                if (tmp.isFile() && !tmp.delete()) {
                    tmp.deleteOnExit();
                }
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
        ApkSigner signer = new ApkSigner.Builder(Collections.singletonList(signerConfig))
                .setInputApk(unsignedApk)
                .setOutputApk(tmpOut)
                .setMinSdkVersion(26)
                .setV1SigningEnabled(false)
                .setV2SigningEnabled(true)
                .setV3SigningEnabled(true)
                .build();
        try {
            signer.sign();
            verify(context, tmpOut);
            java.nio.file.Files.move(tmpOut.toPath(), signedApk.toPath(),
                    java.nio.file.StandardCopyOption.ATOMIC_MOVE,
                    java.nio.file.StandardCopyOption.REPLACE_EXISTING);
        } finally {
            if (tmpOut.isFile() && !tmpOut.delete()) {
                tmpOut.deleteOnExit();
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
            throw new IllegalStateException("Signature check failed. Your previous APK is unchanged.");
        }
        return cert.getEncoded();
    }

    static String selfTest(Context context) throws Exception {
        File unsigned = new File(context.getCacheDir(), "signer-selftest-in.zip");
        File signed = new File(context.getCacheDir(), "signer-selftest-out.apk");
        try {
            try (ZipFile hostApk = new ZipFile(context.getPackageResourcePath());
                 ZipOutputStream zos = new ZipOutputStream(new FileOutputStream(unsigned))) {
                ZipEntry manifest = hostApk.getEntry("AndroidManifest.xml");
                if (manifest != null) {
                    zos.putNextEntry(new ZipEntry("AndroidManifest.xml"));
                    try (java.io.InputStream in = hostApk.getInputStream(manifest)) {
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
            return "ok v2+v3 verified";
        } finally {
            unsigned.delete();
            signed.delete();
        }
    }

    private static X509Certificate generateSelfSignedCert(KeyPair kp) throws Exception {
        long now = System.currentTimeMillis();
        Date notBefore = new Date(now - 86400_000L);
        Date notAfter = new Date(now + 10_000L * 86400_000L);
        byte[] serialBytes = new byte[12];
        new SecureRandom().nextBytes(serialBytes);
        BigInteger serial = new BigInteger(1, serialBytes);

        byte[] sha256WithRsaAlgId = seq(
                oid(new byte[]{0x2a, (byte) 0x86, 0x48, (byte) 0x86, (byte) 0xf7, 0x0d, 0x01, 0x01, 0x0b}),
                new byte[]{0x05, 0x00}
        );
        byte[] cnAttr = set(seq(
                oid(new byte[]{0x55, 0x04, 0x03}),
                utf8("GoSRecomp Local")
        ));
        byte[] name = seq(cnAttr);
        byte[] validity = seq(asn1Time(notBefore), asn1Time(notAfter));
        byte[] spki = kp.getPublic().getEncoded();

        byte[] tbs = seq(
                tagged(0, integer(BigInteger.valueOf(2))),
                integer(serial),
                sha256WithRsaAlgId,
                name,
                validity,
                name,
                spki
        );

        Signature sig = Signature.getInstance("SHA256withRSA");
        sig.initSign(kp.getPrivate());
        sig.update(tbs);
        byte[] sigBytes = sig.sign();

        byte[] certDer = seq(tbs, sha256WithRsaAlgId, bitString(sigBytes));
        CertificateFactory cf = CertificateFactory.getInstance("X.509");
        return (X509Certificate) cf.generateCertificate(new ByteArrayInputStream(certDer));
    }

    private static byte[] wrap(int tag, byte[] content) {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        out.write(tag);
        int len = content.length;
        if (len < 128) {
            out.write(len);
        } else if (len < 256) {
            out.write(0x81);
            out.write(len);
        } else if (len < 65536) {
            out.write(0x82);
            out.write((len >> 8) & 0xFF);
            out.write(len & 0xFF);
        } else {
            out.write(0x83);
            out.write((len >> 16) & 0xFF);
            out.write((len >> 8) & 0xFF);
            out.write(len & 0xFF);
        }
        out.write(content, 0, len);
        return out.toByteArray();
    }

    private static byte[] concat(byte[]... parts) {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        for (byte[] p : parts) {
            out.write(p, 0, p.length);
        }
        return out.toByteArray();
    }

    private static byte[] seq(byte[]... parts) { return wrap(0x30, concat(parts)); }
    private static byte[] set(byte[]... parts) { return wrap(0x31, concat(parts)); }
    private static byte[] tagged(int num, byte[] inner) { return wrap(0xA0 | num, inner); }
    private static byte[] oid(byte[] raw) { return wrap(0x06, raw); }
    private static byte[] utf8(String s) { return wrap(0x0C, s.getBytes(StandardCharsets.UTF_8)); }

    private static byte[] integer(BigInteger v) {
        return wrap(0x02, v.toByteArray());
    }

    private static byte[] bitString(byte[] raw) {
        ByteArrayOutputStream out = new ByteArrayOutputStream(raw.length + 1);
        out.write(0x00);
        out.write(raw, 0, raw.length);
        return wrap(0x03, out.toByteArray());
    }

    private static byte[] asn1Time(Date d) {
        TimeZone utc = TimeZone.getTimeZone("UTC");
        Calendar cal = Calendar.getInstance(utc, Locale.US);
        cal.setTime(d);
        int year = cal.get(Calendar.YEAR);
        if (year >= 2050) {
            SimpleDateFormat fmt = new SimpleDateFormat("yyyyMMddHHmmss'Z'", Locale.US);
            fmt.setTimeZone(utc);
            return wrap(0x18, fmt.format(d).getBytes(StandardCharsets.US_ASCII));
        }
        SimpleDateFormat fmt = new SimpleDateFormat("yyMMddHHmmss'Z'", Locale.US);
        fmt.setTimeZone(utc);
        return wrap(0x17, fmt.format(d).getBytes(StandardCharsets.US_ASCII));
    }
}
