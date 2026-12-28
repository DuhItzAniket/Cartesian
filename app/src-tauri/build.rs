// Commands that are named here need a permission in `capabilities/`; without this list every command
// would be open to the page.
const COMMANDS: &[&str] = &[
    "compute",
    "cancel",
    "progress",
    "save_file",
    "open_file",
    "accept_file",
    "new_file",
    "set_logo",
];

fn main() {
    let manifest = tauri_build::AppManifest::new().commands(COMMANDS);
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(manifest))
        .expect("the configuration of the application is wrong");
}
