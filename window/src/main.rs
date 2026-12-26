//! The window that Raven's own pages are shown in.
//!
//! Raven itself is a program on this computer that serves its pages at an address such as
//! http://127.0.0.1:8765/app/. This looks whether it runs, starts it when it doesn't, and shows
//! those pages. It adds nothing to them, so everything also works in a browser.
//!
//!     raven-window [--address http://127.0.0.1:8765] [-- COMMAND THAT STARTS RAVEN]

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::{
    io::{Read, Write},
    net::{TcpStream, ToSocketAddrs},
    process::{Command, Stdio},
    thread,
    time::{Duration, Instant},
};

use tauri::{
    Manager, Theme, Url, WebviewUrl, WebviewWindowBuilder,
    webview::{Color, NewWindowResponse},
};

const NIGHT: Color = Color(0x17, 0x0d, 0x1c, 0xff);
const PATIENCE: Duration = Duration::from_secs(180); // the first start of a version compiles its files

struct Asked {
    address: Url,
    start: Vec<String>,
}

fn asked() -> Asked {
    let mut given = std::env::args().skip(1);
    let mut address = std::env::var("RAVEN_ADDRESS").unwrap_or_else(|_| "http://127.0.0.1:8765".into());
    while let Some(word) = given.next() {
        match word.as_str() {
            "--address" => address = given.next().unwrap_or(address),
            "--" => break,
            _ => {}
        }
    }
    let address = Url::parse(&address).unwrap_or_else(|_| Url::parse("http://127.0.0.1:8765").expect("a fixed address"));
    Asked { address, start: given.collect() }
}

/// Whether Raven answers there, and not some other program that took the port.
fn is_up(address: &Url) -> bool {
    let (Some(host), Some(port)) = (address.host_str(), address.port_or_known_default()) else { return false };
    let Some(place) = (host, port).to_socket_addrs().ok().and_then(|mut found| found.next()) else { return false };
    let Ok(mut line) = TcpStream::connect_timeout(&place, Duration::from_secs(2)) else { return false };
    let _ = line.set_read_timeout(Some(Duration::from_secs(5)));
    let mut said = String::new();
    let ask = format!("GET /health HTTP/1.1\r\nHost: {host}:{port}\r\nConnection: close\r\n\r\n");
    line.write_all(ask.as_bytes()).is_ok() && line.read_to_string(&mut said).is_ok() && said.contains("local-rag")
}

fn start(words: &[String]) -> std::io::Result<()> {
    let Some((program, rest)) = words.split_first() else { return Ok(()) };
    let mut command = Command::new(program);
    command.args(rest).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x0800_0000); // no black console window
    }
    command.spawn().map(|_| ())
}

fn main() {
    // WebKitGTK shows an empty window with many NVIDIA drivers and on virtual machines when it
    // passes pictures through the graphics card's memory. Without that it only takes a little longer.
    #[cfg(target_os = "linux")]
    if std::env::var_os("WEBKIT_DISABLE_DMABUF_RENDERER").is_none() {
        // SAFETY: nothing else runs yet that could read the environment
        unsafe { std::env::set_var("WEBKIT_DISABLE_DMABUF_RENDERER", "1") };
    }
    let asked = asked();
    let home = asked.address.clone();
    let ours = move |url: &Url| url.origin() == home.origin();

    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.show();
                let _ = window.set_focus();
            }
        }))
        .setup(move |app| {
            let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title(app.package_info().name.clone())
                .inner_size(1360.0, 900.0)
                .min_inner_size(380.0, 480.0)
                .center()
                .theme(Some(Theme::Dark))
                .background_color(NIGHT) // so that nothing is white before the first page is drawn
                .disable_drag_drop_handler() // the page takes dropped files itself, as in a browser
                .on_navigation(move |url| {
                    let inside = matches!(url.scheme(), "tauri" | "about") || url.host_str() == Some("tauri.localhost") || ours(url);
                    if !inside {
                        outside(url);
                    }
                    inside
                })
                .on_new_window(|url, _| {
                    outside(&url);
                    NewWindowResponse::Deny
                })
                .build()?;

            thread::spawn(move || {
                let tell = |words: &str| {
                    let _ = window.eval(format!("document.getElementById('told').textContent = {}", serde_json::json!(words)));
                };
                let began = Instant::now();
                if !is_up(&asked.address) {
                    if let Err(error) = start(&asked.start) {
                        return tell(&format!("Raven couldn't be started: {error}"));
                    }
                    while !is_up(&asked.address) {
                        if began.elapsed() > PATIENCE {
                            return tell("Raven doesn't answer. Close this window and open it again. If that doesn't help, run: raven status");
                        }
                        thread::sleep(Duration::from_millis(250));
                    }
                }
                let mut page = asked.address.clone();
                page.set_path("/app/");
                let _ = window.navigate(page);
            });
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("the window couldn't be opened");
}

/// Everything that isn't Raven's belongs in the person's own browser.
fn outside(url: &Url) {
    if matches!(url.scheme(), "http" | "https" | "mailto") {
        let _ = open::that_detached(url.as_str());
    }
}
