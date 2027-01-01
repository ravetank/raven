//! The window that Proofcrow's own pages are shown in.
//!
//! Proofcrow itself is a program on this computer that serves its pages at an address such as
//! http://127.0.0.1:8765/app/. This looks whether it runs, starts it when it doesn't, and shows
//! those pages. It adds nothing to them, so everything also works in a browser.
//!
//! A Proofcrow that this window started ends with it. One that ran before, because it starts when
//! you sign in or for a chat app, goes on.
//!
//!     proofcrow-window [--address http://127.0.0.1:8765] [-- COMMAND THAT STARTS PROOFCROW]

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::{
    fs,
    io::{Read, Write},
    net::{TcpStream, ToSocketAddrs},
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::{
        Arc, Mutex,
        atomic::{AtomicBool, Ordering},
    },
    thread,
    time::{Duration, Instant},
};

use tauri::{
    Manager, Theme, Url, WebviewUrl, WebviewWindowBuilder,
    webview::{Color, DownloadEvent, NewWindowResponse},
};

use tauri_plugin_window_state::StateFlags;

const NIGHT: Color = Color(0x17, 0x0d, 0x1c, 0xff);
const PATIENCE: Duration = Duration::from_secs(180); // the first start of a version compiles its files

struct Asked {
    address: Url,
    start: Vec<String>,
}

/// What was asked for, and otherwise the Proofcrow that this window was installed with.
fn asked() -> Asked {
    let mut given = std::env::args().skip(1);
    let mut address = std::env::var("PROOFCROW_ADDRESS").ok();
    while let Some(word) = given.next() {
        match word.as_str() {
            "--address" => address = given.next().or(address),
            "--" => break,
            _ => {}
        }
    }
    let mut start: Vec<String> = given.collect();
    let bin = std::env::current_exe().ok().and_then(|own| own.parent().map(Path::to_path_buf)).unwrap_or_default();
    let command = bin.join(if cfg!(windows) { "proofcrow.cmd" } else { "proofcrow" });
    if start.is_empty() && command.exists() {
        start = vec![command.to_string_lossy().into_owned(), "start".into()];
    }
    let address = address.unwrap_or_else(|| format!("http://127.0.0.1:{}", port_beside(&bin)));
    let address = Url::parse(&address).unwrap_or_else(|_| Url::parse("http://127.0.0.1:8765").expect("a fixed address"));
    Asked { address, start }
}

/// The port in the person's settings, which lie in the data folder that the installer noted.
fn port_beside(bin: &Path) -> u16 {
    let place = bin.parent().unwrap_or(bin);
    let data = std::env::var("PROOFCROW_HOME").map(PathBuf::from).ok()
        .or_else(|| fs::read_to_string(place.join("data_folder")).ok().map(|said| PathBuf::from(said.trim())))
        .unwrap_or_else(|| place.join("data"));
    port_in(&fs::read_to_string(data.join("settings.toml")).unwrap_or_default())
}

fn port_in(settings: &str) -> u16 {
    settings.lines()
        .filter_map(|line| line.split_once('='))
        .filter(|(name, _)| name.trim() == "API_PORT")
        .find_map(|(_, value)| value.split('#').next()?.trim().replace('_', "").parse().ok())
        .unwrap_or(8765)
}

/// Ask Proofcrow something in one go. It is on this computer, so nothing more is needed than this.
fn say(address: &Url, words: &str) -> Option<String> {
    let (host, port) = (address.host_str()?, address.port_or_known_default()?);
    let place = (host, port).to_socket_addrs().ok()?.next()?;
    let mut line = TcpStream::connect_timeout(&place, Duration::from_secs(2)).ok()?;
    line.set_read_timeout(Some(Duration::from_secs(5))).ok()?;
    let mut said = String::new();
    line.write_all(format!("{words} HTTP/1.1\r\nHost: {host}:{port}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n").as_bytes()).ok()?;
    line.read_to_string(&mut said).ok()?;
    Some(said)
}

/// Whether an answer is Proofcrow's. The version of July 2026, called Raven, only says "local-rag".
fn is_ours(said: &str) -> bool {
    said.contains(r#""product":"proofcrow""#)
}

/// Whether Proofcrow answers there, and not some other program that took the port.
fn is_up(address: &Url) -> bool {
    say(address, "GET /health").is_some_and(|said| is_ours(&said))
}

/// Whether another program answers there. One that says nothing may be Proofcrow, still waking up.
fn is_taken(address: &Url) -> bool {
    say(address, "GET /health").is_some_and(|said| !said.is_empty() && !is_ours(&said))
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

/// Whether an address is a page of the Proofcrow that this window shows, also at another port of the same computer.
fn same_proofcrow(home: &Url, url: &Url) -> bool {
    url.origin() == home.origin() || (url.scheme() == home.scheme() && url.host_str() == home.host_str() && url.path() == "/app/")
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
    let (address, begin) = (asked.address.clone(), asked.start.clone());
    let ours_to_end = Arc::new(AtomicBool::new(false));
    let started = ours_to_end.clone();
    let home = asked.address.clone();
    // Proofcrow can move to another port, when that setting changes. It is still the same Proofcrow, and the one to stop at the end
    let current = Arc::new(Mutex::new(asked.address.clone()));
    let moved = current.clone();
    let ours = move |url: &Url| {
        if !same_proofcrow(&home, url) {
            return false;
        }
        if let Ok(mut now) = moved.lock() {
            let _ = now.set_port(url.port());
        }
        true
    };

    let made = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.show();
                let _ = window.set_focus();
            }
        }))
        // The window comes back where it was, and as large. It decides itself when it can be seen
        .plugin(tauri_plugin_window_state::Builder::default().with_state_flags(StateFlags::all() & !StateFlags::VISIBLE).build())
        .setup(move |app| {
            let name = app.package_info().name.clone();
            let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title(&name)
                .inner_size(1360.0, 900.0)
                .min_inner_size(380.0, 480.0)
                .center()
                .zoom_hotkeys_enabled(true)
                .theme(Some(Theme::Dark))
                .background_color(NIGHT) // so that nothing is white before the first page is drawn
                .initialization_script(if cfg!(target_os = "linux") { "window.noPlayers = true" } else { "" })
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
                .on_document_title_changed(|window, title| {
                    let _ = window.set_title(&title);
                })
                .on_download(|_, news| {
                    if let DownloadEvent::Requested { destination, .. } = news {
                        *destination = free_place(destination);
                    }
                    true
                })
                .build()?;

            thread::spawn(move || {
                let tell = |words: &str| {
                    let _ = window.eval(format!("document.getElementById('told').textContent = {}", serde_json::json!(words)));
                };
                let began = Instant::now();
                if !is_up(&asked.address) {
                    if asked.start.is_empty() {
                        return tell(&format!("{name} isn't running at {}. Start it, and open this window again.", asked.address));
                    }
                    if is_taken(&asked.address) {
                        let other = asked.address.port_or_known_default().unwrap_or(8765).checked_add(1).unwrap_or(8766);
                        return tell(&format!("Another program already uses {}. Close that one, or give {name} another port with: \
                                              proofcrow set API_PORT {other}. Then open this window again.", asked.address));
                    }
                    started.store(true, Ordering::Relaxed);
                    if let Err(error) = start(&asked.start) {
                        return tell(&format!("{name} couldn't be started: {error}"));
                    }
                    while !is_up(&asked.address) {
                        if began.elapsed() > PATIENCE {
                            return tell(&format!("{name} doesn't answer. Close this window and open it again. If that doesn't help, run: proofcrow status"));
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
        .build(tauri::generate_context!());
    match made {
        Ok(app) => app.run(move |_, event| {
            if matches!(event, tauri::RunEvent::Exit) && ours_to_end.load(Ordering::Relaxed) {
                let now = current.lock().map_or_else(|_| address.clone(), |now| now.clone());
                let _ = say(&now, "POST /app/api/window-closed");
            }
        }),
        // Without the part of Windows or Linux that shows pages, the browser shows them
        Err(_) => {
            if !is_up(&address) {
                let _ = start(&begin);
                let began = Instant::now();
                while !is_up(&address) && began.elapsed() < PATIENCE {
                    thread::sleep(Duration::from_millis(250));
                }
            }
            if let Ok(page) = address.join("/app/") {
                outside(&page);
            }
        }
    }
}

/// Where a file goes that is saved: the downloads, and never over another file.
fn free_place(wanted: &Path) -> PathBuf {
    let file = wanted.file_name().map(PathBuf::from).unwrap_or_else(|| "answer.md".into());
    let folder = wanted.parent().filter(|folder| folder.is_absolute()).map(Path::to_path_buf).or_else(downloads).unwrap_or_else(std::env::temp_dir);
    let (stem, ending) = (file.file_stem().unwrap_or_default().to_string_lossy().into_owned(), file.extension().map(|e| format!(".{}", e.to_string_lossy())).unwrap_or_default());
    (0..).map(|n| folder.join(if n == 0 { format!("{stem}{ending}") } else { format!("{stem} ({n}){ending}") })).find(|place| !place.exists()).expect("a free name")
}

fn downloads() -> Option<PathBuf> {
    let home = PathBuf::from(std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" })?);
    Some(home.join("Downloads")).filter(|folder| folder.is_dir()).or(Some(home))
}

/// Everything that isn't Proofcrow's belongs in the person's own browser.
fn outside(url: &Url) {
    if matches!(url.scheme(), "http" | "https" | "mailto") {
        let _ = open::that_detached(url.as_str());
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn follows_proofcrow_to_another_port_and_nobody_else() {
        let home = Url::parse("http://127.0.0.1:8765").unwrap();
        let same = |text: &str| same_proofcrow(&home, &Url::parse(text).unwrap());
        assert!(same("http://127.0.0.1:8765/documents/a.pdf"));
        assert!(same("http://127.0.0.1:8901/app/#/settings"));
        assert!(!same("http://127.0.0.1:8901/admin"));
        assert!(!same("https://127.0.0.1:8901/app/"));
        assert!(!same("http://example.com/app/"));
    }

    #[test]
    fn knows_proofcrow_from_the_raven_of_july() {
        assert!(is_ours("HTTP/1.1 200 OK\r\n\r\n{\"status\":\"ok\",\"service\":\"local-rag\",\"product\":\"proofcrow\",\"process\":7}"));
        assert!(!is_ours("HTTP/1.1 200 OK\r\n\r\n{\"status\":\"ok\",\"service\":\"local-rag\"}"));
    }

    #[test]
    fn finds_the_port_in_the_settings() {
        assert_eq!(port_in("ANSWER_MODEL = \"a = b\"\nAPI_PORT = 9_000 # mine\n"), 9000);
        assert_eq!(port_in("# API_PORT = 1\nAPI_PORTS = 2"), 8765);
        assert_eq!(port_in("API_PORT = 99999"), 8765);
    }

    #[test]
    fn never_writes_over_a_file() {
        let folder = std::env::temp_dir().join("proofcrow-window-test");
        fs::create_dir_all(&folder).unwrap();
        fs::write(folder.join("a.md"), "").unwrap();
        assert_eq!(free_place(&folder.join("a.md")), folder.join("a (1).md"));
        assert_eq!(free_place(&folder.join("b.md")), folder.join("b.md"));
    }
}
