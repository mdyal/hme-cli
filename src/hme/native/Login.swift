// Private login helper. Cookie messages must be consumed by the Python parent.
import AppKit
import Darwin
import Foundation
import WebKit

func emit(_ event: [String: Any]) {
    guard let data = try? JSONSerialization.data(withJSONObject: event) else { return }
    FileHandle.standardOutput.write(data)
    FileHandle.standardOutput.write(Data([10]))
}

final class LoginWindow: NSObject, NSApplicationDelegate, NSWindowDelegate,
                         WKNavigationDelegate {
    var window: NSWindow!
    var webView: WKWebView!
    var timer: Timer?
    var lastSnapshot: Data?
    var finished = false
    var openedSignIn = false
    let china = CommandLine.arguments.contains("--china")
    let smoke = CommandLine.arguments.contains("--smoke")

    func applicationDidFinishLaunching(_ notification: Notification) {
        let menuBar = NSMenu()
        let appMenuItem = NSMenuItem()
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "Quit", action: #selector(NSApplication.terminate(_:)),
                        keyEquivalent: "q")
        appMenuItem.submenu = appMenu
        menuBar.addItem(appMenuItem)

        let editMenuItem = NSMenuItem()
        let editMenu = NSMenu(title: "Edit")
        for (title, action, key) in [
            ("Undo", "undo:", "z"),
            ("Redo", "redo:", "Z"),
            ("Cut", "cut:", "x"),
            ("Copy", "copy:", "c"),
            ("Paste", "paste:", "v"),
            ("Select All", "selectAll:", "a"),
        ] {
            editMenu.addItem(withTitle: title, action: NSSelectorFromString(action),
                             keyEquivalent: key)
        }
        editMenuItem.submenu = editMenu
        menuBar.addItem(editMenuItem)
        NSApp.mainMenu = menuBar

        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        webView = WKWebView(frame: .zero, configuration: configuration)
        webView.navigationDelegate = self
        window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 1000, height: 780),
            styleMask: [.titled, .closable, .resizable, .miniaturizable],
            backing: .buffered, defer: false
        )
        window.title = "Hide My Email — Apple sign-in"
        window.contentView = webView
        window.delegate = self
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)

        DispatchQueue.global().async {
            while let line = readLine() {
                if line == "success" {
                    DispatchQueue.main.async { self.finish("verified") }
                    return
                }
            }
            DispatchQueue.main.async { self.finish("cancelled") }
        }
        Timer.scheduledTimer(withTimeInterval: smoke ? 20 : 300, repeats: false) { _ in
            self.finish("timeout")
        }
        if smoke {
            webView.loadHTMLString("<h1>Hide My Email native login check</h1>", baseURL: nil)
        } else {
            webView.load(URLRequest(url: URL(string:
                china ? "https://www.icloud.com.cn/" : "https://www.icloud.com/"
            )!))
            timer = Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { _ in
                self.openSignIn()
                self.captureCookies()
            }
        }
        emit(["event": "window_ready"])
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard smoke else { openSignIn(); return }
        let store = webView.configuration.websiteDataStore.httpCookieStore
        let cookie = HTTPCookie(properties: [
            .name: "hme_probe", .value: "local-only", .domain: ".example.invalid",
            .path: "/", .secure: "TRUE"
        ])!
        store.setCookie(cookie) {
            store.getAllCookies { cookies in
                let matched = cookies.contains { $0.name == "hme_probe" && $0.isSecure }
                self.finish(matched ? "smoke_pass" : "smoke_failed")
            }
        }
    }

    func captureCookies() {
        webView.configuration.websiteDataStore.httpCookieStore.getAllCookies { cookies in
            guard !self.finished else { return }
            let root = self.china ? "icloud.com.cn" : "icloud.com"
            let relevant = cookies.filter {
                let host = $0.domain.trimmingCharacters(in: CharacterSet(charactersIn: "."))
                return host == root || host.hasSuffix("." + root)
            }
            guard !relevant.isEmpty else { return }
            let records: [[String: Any]] = relevant.map { cookie in
                ["name": cookie.name, "value": cookie.value, "domain": cookie.domain,
                 "path": cookie.path, "secure": cookie.isSecure, "httpOnly": cookie.isHTTPOnly,
                 "expires": cookie.expiresDate?.timeIntervalSince1970 ?? -1,
                 "domainSpecified": cookie.domain.hasPrefix(".")]
            }
            let event: [String: Any] = ["event": "cookies", "cookies": records]
            let data = try? JSONSerialization.data(withJSONObject: event, options: [.sortedKeys])
            if data != self.lastSnapshot {
                self.lastSnapshot = data
                emit(event)
            }
        }
    }

    func openSignIn() {
        guard !openedSignIn else { return }
        let script = """
        (() => {
            if (!['www.icloud.com', 'www.icloud.com.cn'].includes(location.hostname)) return false;
            const control = [...document.querySelectorAll('*')].find(element =>
                element.textContent.trim() === 'Sign In' && element.getClientRects().length &&
                ![...element.children].some(child => child.textContent.trim() === 'Sign In'));
            if (!control) return false;
            control.click();
            return true;
        })()
        """
        webView.evaluateJavaScript(script) { result, _ in
            if result as? Bool == true {
                self.openedSignIn = true
            }
        }
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        finish("web_process_failed")
    }

    func windowWillClose(_ notification: Notification) { finish("cancelled") }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if !finished {
            finished = true
            emit(["event": "cancelled"])
        }
        return .terminateNow
    }

    func finish(_ event: String) {
        guard !finished else { return }
        finished = true
        timer?.invalidate()
        emit(["event": event])
        NSApp.terminate(nil)
    }
}

// Refuse interactive stdout so session cookies cannot appear in a terminal.
guard isatty(STDOUT_FILENO) == 0 else {
    FileHandle.standardError.write(Data("Launch this helper through hme login.\n".utf8))
    exit(2)
}
let app = NSApplication.shared
let delegate = LoginWindow()
app.setActivationPolicy(.regular)
app.delegate = delegate
app.run()
