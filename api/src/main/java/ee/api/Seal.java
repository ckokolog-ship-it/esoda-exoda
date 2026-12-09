package ee.api;

import javax.crypto.Cipher;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.util.Base64;

/**
 * A password of a file of settings (link.properties), never there as it is: "enc:" and AES-256-GCM of it (a random
 * nonce of 12 bytes, its tag of 16), in Base64. The key: 32 random bytes in Base64, in a file of its own, apart --
 * EE_LINK_KEY, else /etc/ee-api/link.key, else link.key beside the file of the settings.
 * The file of the settings alone (a backup, a copy, a screen) gives no password; the key is what guards it.
 *
 * <pre>
 *   java -cp ee-api.jar ee.api.Seal &lt; the password      its "enc:..." (the key: EE_LINK_KEY or /etc/ee-api/link.key)
 * </pre>
 */
public final class Seal {
    static final String PREFIX = "enc:";
    private static final byte[] AAD = "ee-link".getBytes(StandardCharsets.UTF_8);
    private static final SecureRandom RANDOM = new SecureRandom();

    private Seal() {
    }

    /** the file of the key: EE_LINK_KEY; else /etc/ee-api/link.key; else link.key beside the settings */
    static Path keyFile(Path settings) {
        String env = System.getenv("EE_LINK_KEY");
        if (env != null && !env.isBlank()) {
            return Path.of(env);
        }
        Path etc = Path.of("/etc/ee-api/link.key");
        if (Files.isReadable(etc) || settings == null) {
            return etc;
        }
        Path dir = settings.toAbsolutePath().getParent();
        return dir == null ? Path.of("link.key") : dir.resolve("link.key");
    }

    static byte[] key(Path f) throws IOException {
        byte[] k = Base64.getDecoder().decode(Files.readString(f, StandardCharsets.US_ASCII).trim());
        if (k.length != 32) {
            throw new IOException(f + ": not a key of 32 bytes");
        }
        return k;
    }

    static String seal(String plain, byte[] key) throws GeneralSecurityException {
        byte[] iv = new byte[12];
        RANDOM.nextBytes(iv);
        Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
        c.init(Cipher.ENCRYPT_MODE, new SecretKeySpec(key, "AES"), new GCMParameterSpec(128, iv));
        c.updateAAD(AAD);
        byte[] ct = c.doFinal(plain.getBytes(StandardCharsets.UTF_8));
        byte[] all = new byte[iv.length + ct.length];
        System.arraycopy(iv, 0, all, 0, iv.length);
        System.arraycopy(ct, 0, all, iv.length, ct.length);
        return PREFIX + Base64.getEncoder().encodeToString(all);
    }

    /** "enc:..." opened with the key (a wrong key or a changed text: GeneralSecurityException) */
    static String open(String sealed, byte[] key) throws GeneralSecurityException {
        byte[] all = Base64.getDecoder().decode(sealed.substring(PREFIX.length()).trim());
        if (all.length < 12 + 16) {
            throw new GeneralSecurityException("too short");
        }
        Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
        c.init(Cipher.DECRYPT_MODE, new SecretKeySpec(key, "AES"), new GCMParameterSpec(128, all, 0, 12));
        c.updateAAD(AAD);
        return new String(c.doFinal(all, 12, all.length - 12), StandardCharsets.UTF_8);
    }

    /** the password on stdin (one line), its "enc:..." on stdout */
    public static void main(String[] args) throws Exception {
        String pw = new String(System.in.readAllBytes(), StandardCharsets.UTF_8).strip();
        if (pw.isEmpty()) {
            System.err.println("== Seal: the password on stdin");
            System.exit(2);
        }
        System.out.println(seal(pw, key(keyFile(null))));
    }
}
