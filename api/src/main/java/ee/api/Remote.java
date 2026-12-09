package ee.api;

import java.io.IOException;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.Map;

/**
 * Another system of the lab, read by its REST (bk-api, mm-api) as a user of its own (link.sh makes it): a login,
 * its token kept, again when it expires (401), a logout at the end of a run. Only GET.
 */
final class Remote {
    private static final HttpClient HTTP = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(10))
            .proxy(java.net.ProxySelector.of(null)).build();
    final String name;
    private final String url;
    private final String user;
    private final String password;
    private String token;

    Remote(String name, String url, String user, String password) {
        this.name = name;
        this.url = url == null ? "" : url.trim().replaceAll("/+$", "");
        this.user = user == null ? "" : user.trim();
        this.password = password == null ? "" : password;
    }

    boolean configured() {
        return !url.isEmpty() && !user.isEmpty() && !password.isEmpty();
    }

    String where() {
        return url + " (" + user + ")";
    }

    static String enc(String s) {
        return URLEncoder.encode(s, StandardCharsets.UTF_8);
    }

    /** the answer of a GET, as JSON (an IOException: not there, refused, or an error of it) */
    Object get(String path) throws IOException, InterruptedException {
        if (token == null) {
            login();
        }
        HttpResponse<String> r = send("GET", path, null);
        if (r.statusCode() == 401) {                  // (its session ended: once more)
            login();
            r = send("GET", path, null);
        }
        if (r.statusCode() != 200) {
            throw new IOException(name + " " + path + ": " + r.statusCode() + " " + brief(r.body()));
        }
        return Http.GSON.fromJson(r.body(), Object.class);
    }

    void logout() {
        if (token == null) {
            return;
        }
        try {
            send("POST", "/api/auth/logout", Map.of());
        } catch (IOException e) {
            System.err.println("== ee-api: " + name + ", its logout: " + e);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
        token = null;
    }

    private void login() throws IOException, InterruptedException {
        token = null;
        HttpResponse<String> r = send("POST", "/api/auth/login", Map.of("username", user, "password", password));
        Object o = r.statusCode() == 200 ? Http.GSON.fromJson(r.body(), Object.class) : null;
        if (o instanceof Map<?, ?> m && m.get("token") instanceof String t) {
            token = t;
            return;
        }
        throw new IOException(name + ": the login of " + user + " refused (" + r.statusCode() + ")");
    }

    private HttpResponse<String> send(String method, String path, Object body) throws IOException, InterruptedException {
        HttpRequest.Builder b = HttpRequest.newBuilder(URI.create(url + path)).timeout(Duration.ofSeconds(60));
        if (body == null) {
            b.GET();
        } else {
            b.header("Content-Type", "application/json; charset=utf-8")
                    .method(method, HttpRequest.BodyPublishers.ofString(Http.GSON.toJson(body), StandardCharsets.UTF_8));
        }
        if (token != null) {
            b.header("Authorization", "Bearer " + token);
        }
        return HTTP.send(b.build(), HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
    }

    private static String brief(String s) {
        if (s == null) {
            return "";
        }
        Object o;
        try {
            o = Http.GSON.fromJson(s, Object.class);
        } catch (RuntimeException e) {
            o = null;
        }
        if (o instanceof Map<?, ?> m && m.get("message") != null) {
            return String.valueOf(m.get("message"));
        }
        return s.length() > 200 ? s.substring(0, 200) : s;
    }
}
