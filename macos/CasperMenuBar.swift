// Casper in the Mac menu bar: the web app in its own window, shown or hidden with Control-Option-C.
// Build with `make menubar`. The server is not started here: run `make run` first.
import Carbon.HIToolbox
import Cocoa
import UserNotifications
import WebKit

/// `--notify <text>`: post one notification as Casper, so clicking it opens Casper, then quit.
private func postAndExit(_ text: String) -> Never {
    let center = UNUserNotificationCenter.current()
    let done = DispatchSemaphore(value: 0)
    var problem: Error?
    center.requestAuthorization(options: [.alert, .sound]) { granted, error in
        guard granted else {
            problem = error ?? NSError(domain: "Casper", code: 1, userInfo: [NSLocalizedDescriptionKey: "notifications are turned off for Casper"])
            done.signal()
            return
        }
        let content = UNMutableNotificationContent()
        content.title = "Casper"
        content.body = text
        content.sound = .default
        center.add(UNNotificationRequest(identifier: UUID().uuidString, content: content, trigger: nil)) { error in
            problem = error
            done.signal()
        }
    }
    if done.wait(timeout: .now() + 8) == .timedOut { exit(2) }
    if let problem {
        FileHandle.standardError.write(Data("\(problem.localizedDescription)\n".utf8))
        exit(1)
    }
    exit(0)
}

final class App: NSObject, NSApplicationDelegate, NSWindowDelegate, WKUIDelegate, WKNavigationDelegate, WKDownloadDelegate, UNUserNotificationCenterDelegate {
    private let home = URL(string: Bundle.main.object(forInfoDictionaryKey: "CasperURL") as? String ?? "http://localhost:8000")!
    // `--check <file>` writes whether the microphone works inside this window, then quits.
    private let checkFile = CommandLine.arguments.firstIndex(of: "--check").map { CommandLine.arguments[$0 + 1] }
    private var item: NSStatusItem!
    private var window: NSWindow!
    private var web: WKWebView!
    private var failed = true

    // Set before launch ends, or the click that started the app is lost.
    func applicationWillFinishLaunching(_ notification: Notification) {
        UNUserNotificationCenter.current().delegate = self
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
                                withCompletionHandler done: @escaping () -> Void) {
        DispatchQueue.main.async { self.show() }
        done()
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
        show()
        return false
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let config = WKWebViewConfiguration()
        // Reminders speak without a click first.
        config.mediaTypesRequiringUserActionForPlayback = []
        web = WKWebView(frame: .zero, configuration: config)
        web.uiDelegate = self
        web.navigationDelegate = self

        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 440, height: 720),
                          styleMask: [.titled, .closable, .resizable, .miniaturizable], backing: .buffered, defer: false)
        window.title = "Casper"
        window.contentView = web
        window.delegate = self
        window.isReleasedWhenClosed = false
        window.center()
        window.setFrameAutosaveName("Casper")

        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        item.button?.title = "👻"
        item.button?.toolTip = "Casper (⌃⌥C)"
        let menu = NSMenu()
        menu.addItem(withTitle: "Show or hide Casper  ⌃⌥C", action: #selector(toggle), keyEquivalent: "")
        menu.addItem(withTitle: "Reload", action: #selector(load), keyEquivalent: "")
        menu.addItem(.separator())
        menu.addItem(withTitle: "Quit Casper", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        item.menu = menu

        addEditMenu()
        registerHotKey()
        load()
        show()
        // Ask now, while Casper is in front, not when the first reminder goes off.
        UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) { _, _ in }
    }

    /// Without a main menu, copy and paste shortcuts do nothing in a web view.
    private func addEditMenu() {
        let edit = NSMenu(title: "Edit")
        for (title, action, key) in [("Undo", "undo:", "z"), ("Cut", "cut:", "x"), ("Copy", "copy:", "c"),
                                     ("Paste", "paste:", "v"), ("Select All", "selectAll:", "a"), ("Close", "performClose:", "w")] {
            edit.addItem(withTitle: title, action: Selector(action), keyEquivalent: key)
        }
        let main = NSMenu()
        let holder = NSMenuItem()
        holder.submenu = edit
        main.addItem(holder)
        NSApp.mainMenu = main
    }

    /// A Carbon hot key works from any app and needs no accessibility permission.
    private func registerHotKey() {
        var type = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
        InstallEventHandler(GetApplicationEventTarget(), { _, _, pointer in
            Unmanaged<App>.fromOpaque(pointer!).takeUnretainedValue().toggle()
            return noErr
        }, 1, &type, Unmanaged.passUnretained(self).toOpaque(), nil)
        var ref: EventHotKeyRef?
        let status = RegisterEventHotKey(UInt32(kVK_ANSI_C), UInt32(controlKey | optionKey),
                                         EventHotKeyID(signature: OSType(0x4353_5052), id: 1),
                                         GetApplicationEventTarget(), 0, &ref)
        if status != noErr { NSLog("Casper: the shortcut is taken by another app (\(status))") }
    }

    @objc func toggle() {
        if window.isVisible && NSApp.isActive { window.orderOut(nil) } else { show() }
    }

    private func show() {
        if failed { load() }
        NSApp.activate(ignoringOtherApps: true)
        window.makeKeyAndOrderFront(nil)
    }

    @objc private func load() {
        failed = false
        web.load(URLRequest(url: home))
    }

    // Closing only hides, so timers and reminders still ring.
    func windowShouldClose(_ sender: NSWindow) -> Bool {
        window.orderOut(nil)
        return false
    }

    private func isHome(_ host: String, _ port: Int) -> Bool { host == home.host && port == home.port }

    func webView(_ webView: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin, initiatedByFrame frame: WKFrameInfo,
                 type: WKMediaCaptureType, decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        decisionHandler(type == .microphone && isHome(origin.host, origin.port) ? .grant : .deny)
    }

    // Only Casper's own pages stay in the window; links such as research sources open in the browser.
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url else { return decisionHandler(.cancel) }
        if action.shouldPerformDownload { return decisionHandler(.download) }
        if url.scheme == "blob" || isHome(url.host ?? "", url.port ?? 0) && action.targetFrame != nil { return decisionHandler(.allow) }
        if url.scheme == "http" || url.scheme == "https" { NSWorkspace.shared.open(url) }
        decisionHandler(.cancel)
    }

    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        download.delegate = self
    }

    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String,
                  completionHandler: @escaping (URL?) -> Void) {
        let folder = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask)[0]
        let name = suggestedFilename as NSString
        var target = folder.appendingPathComponent(suggestedFilename)
        var copy = 2
        while FileManager.default.fileExists(atPath: target.path) {
            let suffix = name.pathExtension.isEmpty ? "" : ".\(name.pathExtension)"
            target = folder.appendingPathComponent("\(name.deletingPathExtension) \(copy)\(suffix)")
            copy += 1
        }
        completionHandler(target)
    }

    // The attach button.
    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping ([URL]?) -> Void) {
        let panel = NSOpenPanel()
        completionHandler(panel.runModal() == .OK ? panel.urls : nil)
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        failed = true
        if checkFile != nil { finishCheck("page did not load: \(error.localizedDescription)") }
        web.loadHTMLString("<body style='font:16px -apple-system;background:#191715;color:#f3ede3;padding:40px'>"
            + "Casper isn't running. Start it with <code>make run</code>, then choose Reload from the 👻 menu.</body>", baseURL: nil)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard checkFile != nil, !failed else { return }
        // The same steps the page takes to hear you: microphone, audio context, worklet.
        let script = """
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
        const context = new AudioContext()
        const source = "registerProcessor('c', class extends AudioWorkletProcessor { process(i) { if (i[0][0]) this.port.postMessage(1); return true } })"
        await context.audioWorklet.addModule(URL.createObjectURL(new Blob([source], { type: 'text/javascript' })))
        await context.resume()
        let blocks = 0
        const node = new AudioWorkletNode(context, 'c')
        node.port.onmessage = () => blocks++
        context.createMediaStreamSource(stream).connect(node)
        await new Promise((done) => setTimeout(done, 1500))
        stream.getTracks().forEach((track) => track.stop())
        return `microphone ok: ${blocks} audio blocks in 1.5 s, context ${context.state}`
        """
        web.callAsyncJavaScript(script, arguments: [:], in: nil, in: .page) { result in
            switch result {
            case .success(let text): self.finishCheck("\(text)")
            case .failure(let error): self.finishCheck("microphone failed: \(error)")
            }
        }
    }

    private func finishCheck(_ line: String) {
        try? (line + "\n").write(toFile: checkFile!, atomically: true, encoding: .utf8)
        NSApp.terminate(nil)
    }
}

if let flag = CommandLine.arguments.firstIndex(of: "--notify"), flag + 1 < CommandLine.arguments.count {
    postAndExit(CommandLine.arguments[flag + 1])
}
let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
