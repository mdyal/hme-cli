// Experimental native login helper. Launch through run.py, which consumes
// cookie snapshots over a private pipe and never prints them.
import AppKit
import Foundation
import WebKit

func emit(_ event: [String: Any]) {
    guard let data = try? JSONSerialization.data(withJSONObject: event) else { return }
    FileHandle.standardOutput.write(data)
    FileHandle.standardOutput.write(Data([10]))
}

final class LoginWindow: NSObject, NSApplicationDelegate, NSWindowDelegate,
                         WKNavigationDelegate, WKScriptMessageHandler {
    var window: NSWindow!
    var webView: WKWebView!
    var timer: Timer?
    var lastSnapshot: Data?
    var finished = false
    var polls = 0
    var openedSignIn = false
    var smoke = CommandLine.arguments.contains("--smoke")
    var china = CommandLine.arguments.contains("--china")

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
        if CommandLine.arguments.contains("--safari-identity") {
            let version = Bundle(path: "/Applications/Safari.app")?
                .object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "27.0"
            configuration.applicationNameForUserAgent = "Version/\(version) Safari/605.1.15"
        }
        let diagnostics = """
        window.__hmeProbeErrors = [];
        window.__hmeProbeNetwork = [];
        const originalConsoleError = console.error;
        console.error = function(...args) {
            window.__hmeProbeErrors.push({kind: 'console', types: args.map(arg =>
                arg && arg.name ? arg.name : typeof arg)});
            return originalConsoleError.apply(this, args);
        };
        const probeHost = value => { try { return new URL(value, location.href).hostname; }
            catch (_) { return ''; } };
        const originalFetch = window.fetch;
        window.fetch = function(...args) {
            const record = {host: probeHost(args[0]?.url || args[0]), state: 'pending'};
            window.__hmeProbeNetwork.push(record);
            return originalFetch.apply(this, args).then(response => {
                record.state = 'complete'; record.status = response.status; return response;
            }, error => { record.state = 'failed'; throw error; });
        };
        const originalOpen = XMLHttpRequest.prototype.open;
        XMLHttpRequest.prototype.open = function(method, url, ...args) {
            this.__hmeProbeRequest = {host: probeHost(url), state: 'pending'};
            window.__hmeProbeNetwork.push(this.__hmeProbeRequest);
            this.addEventListener('loadend', () => {
                this.__hmeProbeRequest.state = 'complete';
                this.__hmeProbeRequest.status = this.status;
            });
            return originalOpen.call(this, method, url, ...args);
        };
        window.addEventListener('error', event => {
            const target = event.target;
            const source = target && (target.src || target.href);
            let host = '';
            try { host = source ? new URL(source).hostname : ''; } catch (_) {}
            window.__hmeProbeErrors.push({
                kind: source ? 'resource' : 'javascript', host,
                type: event.error && event.error.name || ''
            });
        }, true);
        window.addEventListener('unhandledrejection', event => {
            window.__hmeProbeErrors.push({kind: 'promise', type: event.reason?.name || ''});
        });
        if (window.top !== window) setInterval(() => {
            window.webkit.messageHandlers.hmeProbe.postMessage({
                host: location.hostname, ready: document.readyState,
                inputs: document.querySelectorAll('input').length,
                buttons: document.querySelectorAll('button').length,
                failures: window.__hmeProbeErrors, network: window.__hmeProbeNetwork
            });
        }, 10000);
        """
        configuration.userContentController.add(self, name: "hmeProbe")
        if CommandLine.arguments.contains("--diagnostics") {
            configuration.userContentController.addUserScript(WKUserScript(
                source: diagnostics, injectionTime: .atDocumentStart, forMainFrameOnly: false
            ))
        }
        webView = WKWebView(frame: .zero, configuration: configuration)
        webView.navigationDelegate = self
        window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 1000, height: 780),
            styleMask: [.titled, .closable, .resizable, .miniaturizable],
            backing: .buffered, defer: false
        )
        window.title = "Hide My Email — native WebKit compatibility test"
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
            webView.loadHTMLString("<h1>Native WebKit compatibility test</h1>", baseURL: nil)
        } else {
            webView.load(URLRequest(url: URL(string:
                china ? "https://www.icloud.com.cn/" : "https://www.icloud.com/"
            )!))
            timer = Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { _ in
                self.openSignIn()
                self.captureCookies()
                self.polls += 1
                if self.polls % 5 == 0 && CommandLine.arguments.contains("--diagnostics") {
                    self.captureDiagnostics()
                }
            }
        }
        emit(["event": "window_ready"])
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        if !smoke {
            emit(["event": "page_loaded"])
            openSignIn()
            return
        }
        let cookie = HTTPCookie(properties: [
            .domain: ".example.invalid", .path: "/", .name: "hme_probe",
            .value: "local-only", .secure: "TRUE", .expires: Date(timeIntervalSinceNow: 60)
        ])!
        let store = webView.configuration.websiteDataStore.httpCookieStore
        store.setCookie(cookie) {
            store.getAllCookies { cookies in
                let matched = cookies.contains { $0.name == "hme_probe" && $0.isSecure }
                self.finish(matched ? "smoke_pass" : "smoke_failed")
            }
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
                 withError error: Error) {
        // Report only a numeric error code, never URLs, cookies, or page contents.
        emit(["event": "navigation_failed", "code": (error as NSError).code])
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

    func userContentController(_ userContentController: WKUserContentController,
                               didReceive message: WKScriptMessage) {
        if let summary = message.body as? [String: Any] {
            emit(["event": "frame_diagnostics", "summary": summary])
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        emit(["event": "navigation", "host": navigationAction.request.url?.host ?? "",
              "main": navigationAction.targetFrame?.isMainFrame ?? false])
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationResponse: WKNavigationResponse,
                 decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        if let response = navigationResponse.response as? HTTPURLResponse {
            emit(["event": "navigation_response", "host": response.url?.host ?? "",
                  "status": response.statusCode, "main": navigationResponse.isForMainFrame])
        }
        decisionHandler(.allow)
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
                emit(["event": "sign_in_opened"])
            }
        }
    }

    func captureDiagnostics() {
        let script = """
        JSON.stringify({
            ready: document.readyState, host: location.hostname,
            inputs: document.querySelectorAll('input').length,
            buttons: document.querySelectorAll('button').length,
            frames: document.querySelectorAll('iframe').length,
            frameLayout: [...document.querySelectorAll('iframe')].map(frame => {
                const rect = frame.getBoundingClientRect();
                const style = getComputedStyle(frame);
                return {top: rect.top, left: rect.left, width: rect.width, height: rect.height,
                    display: style.display, visibility: style.visibility, opacity: style.opacity};
            }),
            scripts: document.scripts.length,
            userAgent: navigator.userAgent,
            animations: document.getAnimations().map(a => ({state: a.playState,
                time: a.currentTime, rate: a.playbackRate})),
            media: [...document.querySelectorAll('video')].map(v => ({
                paused: v.paused, ended: v.ended, ready: v.readyState,
                network: v.networkState, time: v.currentTime, muted: v.muted,
                autoplay: v.autoplay, error: v.error?.code || 0
            })),
            actions: [...document.querySelectorAll('button,a')].map(element => {
                const text = element.textContent.trim();
                const rect = element.getBoundingClientRect();
                return {label: /^(sign in|learn more|continue)$/i.test(text) ? text : '[other]',
                    signIn: /sign\\s*in/i.test(text + ' ' + element.getAttribute('aria-label')),
                    visible: rect.width > 0 && rect.height > 0,
                    top: Math.round(rect.top)};
            }),
            viewportHeight: innerHeight, pageHeight: document.documentElement.scrollHeight,
            resources: performance.getEntriesByType('resource').length,
            network: window.__hmeProbeNetwork || [],
            visibility: document.visibilityState,
            cookiesEnabled: navigator.cookieEnabled, language: navigator.language,
            failures: window.__hmeProbeErrors || [],
            failedResponses: performance.getEntriesByType('resource')
                .filter(r => r.responseStatus >= 400)
                .map(r => ({host: new URL(r.name).hostname, status: r.responseStatus}))
        })
        """
        webView.evaluateJavaScript(script) { result, error in
            if let value = result as? String,
               let data = value.data(using: .utf8),
               let summary = try? JSONSerialization.jsonObject(with: data) {
                emit(["event": "diagnostics", "summary": summary])
            } else {
                emit(["event": "diagnostics_failed", "code": (error as NSError?)?.code ?? 0])
            }
        }
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        finish("web_process_failed")
    }

    func windowWillClose(_ notification: Notification) { finish("cancelled") }

    func finish(_ event: String) {
        guard !finished else { return }
        finished = true
        timer?.invalidate()
        emit(["event": event])
        NSApp.terminate(nil)
    }
}

let app = NSApplication.shared
let delegate = LoginWindow()
app.setActivationPolicy(.regular)
app.delegate = delegate
app.run()
