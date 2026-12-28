fn main() {
    // Commands that are named here need a permission in `capabilities/`; without this list every
    // command would be open to the page.
    let manifest = tauri_build::AppManifest::new().commands(&["plot", "cancel"]);
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(manifest))
        .expect("the configuration of the application is wrong");
}
