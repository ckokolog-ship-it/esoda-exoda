package ee.api;

import com.sun.net.httpserver.HttpServer;

import java.net.InetSocketAddress;
import java.util.concurrent.Executors;

/**
 * ee-api: the REST service and the pages of the book of income and expenses. Its settings come from the
 * environment (no password in a file or in an argument):
 *
 * <pre>
 *   EE_API_BIND      the address it listens on (127.0.0.1: only this computer; 0.0.0.0: the network)
 *   EE_API_PORT      its port (8095)
 *   EE_DB_URL        the database (jdbc:oracle:thin:/@EE_DB: the alias of the wallet)
 *   EE_TNS_ADMIN     the folder of tnsnames.ora and sqlnet.ora, and of the wallet
 *   EE_WALLET        the folder of the wallet (EE_TNS_ADMIN/forms_wallet)
 *   EE_DB_USER, EE_DB_PASSWORD   without a wallet (a test database): user and password
 *   EE_BANK_URL      bk-api, that checks the passwords of the users (e.g. http://127.0.0.1:8081)
 *   EE_LINK_FILE     the links with the bank and the mini market (/etc/ee-api/link.properties: Link)
 *   EE_LINK_MINUTES  how often they run (15; 0: only from the page)
 * </pre>
 */
public final class Main {
    private Main() {
    }

    public static void main(String[] args) throws Exception {
        String bind = env("EE_API_BIND", "127.0.0.1");
        int port = Integer.parseInt(env("EE_API_PORT", "8095"));
        Db db = Db.fromEnvironment();
        HttpServer server = HttpServer.create(new InetSocketAddress(bind, port), 64);
        Link link = Link.fromEnvironment(db);
        new Api(db, new Bank(env("EE_BANK_URL", "")), link).register(server);
        Web.register(server);
        server.setExecutor(Executors.newFixedThreadPool(8));
        server.start();
        System.out.println("== ee-api: http://" + bind + ":" + port + "/");
        link.start();
    }

    static String env(String name, String fallback) {
        String v = System.getenv(name);
        return v == null || v.isBlank() ? fallback : v;
    }
}
