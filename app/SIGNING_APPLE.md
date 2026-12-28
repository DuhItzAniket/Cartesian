# Signing for macOS and iOS

What to do once a membership of the Apple Developer Program exists. Until then the macOS build has an ad hoc signature and the iOS build has none. No step was carried out yet; the names of the variables were read in the source of the Tauri program 2.13.1 and in its documentation on 28 December 2026.

A Mac is not needed. The keys are made with OpenSSL on Windows (Git Bash) or Linux, and the signing runs on the macOS computers of GitHub.

**Never put a file of these steps into the repository.** Keep `apple.key`, the `.p12` files, the `.p8` file and the passwords in two safe places outside of it.

## 1. Account

1. Join at <https://developer.apple.com/programs/enroll/> (99 USD a year). As an individual, your legal name is shown to users.
2. Note the Team ID, ten characters, under "Membership details" at <https://developer.apple.com/account>.

## 2. Decide the identifier

The trial uses `io.github.duhitzaniket.cartesian.trial`. For a release choose the final identifier first and set `identifier`, `productName` and `version` in `src-tauri/tauri.conf.json`. After the first upload to App Store Connect the identifier cannot be changed.

## 3. Certificates

Make one key and one request:

```bash
openssl req -new -newkey rsa:2048 -nodes -keyout apple.key -out apple.csr -subj "/CN=Cartesian signing/C=IN"
```

At <https://developer.apple.com/account/resources/certificates> create two certificates and upload `apple.csr` for each:

- "Developer ID Application" for macOS downloads outside the App Store (only the holder of the account can create it);
- "Apple Distribution" for iOS.

Download both `.cer` files and pack each with the key. Choose a password when asked:

```bash
openssl x509 -inform DER -in developerID_application.cer -out macos.pem
openssl pkcs12 -export -legacy -inkey apple.key -in macos.pem -out macos.p12
openssl x509 -inform DER -in distribution.cer -out ios.pem
openssl pkcs12 -export -legacy -inkey apple.key -in ios.pem -out ios.p12
base64 -w0 macos.p12 > macos.p12.txt
base64 -w0 ios.p12 > ios.p12.txt
```

In Git Bash on Windows, put `MSYS_NO_PATHCONV=1` before the first command; otherwise the shell changes the text after `-subj`. `-legacy` is needed with OpenSSL 3, because the key store of macOS does not read the newer format.

## 4. Identifier and profile for iOS

1. At <https://developer.apple.com/account/resources/identifiers> register an App ID with the identifier of step 2. No capability is needed.
2. At <https://developer.apple.com/account/resources/profiles> create a profile "App Store Connect" for this App ID and the certificate "Apple Distribution". Download it and encode it: `base64 -w0 profile.mobileprovision > profile.txt`.

## 5. Key for uploads and notarisation

1. At <https://appstoreconnect.apple.com/access/integrations/api> create a team key with the role "App Manager".
2. Note the Issuer ID and the Key ID. Download `AuthKey_KEYID.p8`; this is possible only once.

## 6. Secrets on GitHub

In the repository: "Settings", "Environments", new environment `apple-signing`, and add yourself as a required reviewer. Then no pull request can use the secrets without your approval. Add there:

| Secret | Content |
|---|---|
| `APPLE_CERTIFICATE` | `macos.p12.txt` |
| `APPLE_CERTIFICATE_PASSWORD` | password of `macos.p12` |
| `APPLE_SIGNING_IDENTITY` | `Developer ID Application: NAME (TEAMID)` |
| `IOS_CERTIFICATE` | `ios.p12.txt` |
| `IOS_CERTIFICATE_PASSWORD` | password of `ios.p12` |
| `IOS_MOBILE_PROVISION` | `profile.txt` |
| `APPLE_DEVELOPMENT_TEAM` | the Team ID |
| `APPLE_API_ISSUER`, `APPLE_API_KEY` | Issuer ID and Key ID |
| `APPLE_API_KEY_CONTENT` | text of the `.p8` file |

## 7. Workflow

Make a separate workflow for signed builds that is started only by hand, with `environment: apple-signing`. Do not add the secrets to `app.yml`, which runs for pull requests. Copy the jobs `macos` and `ios` and change the following. In both jobs, first:

```yaml
      - name: Store the key for uploads
        env:
          CONTENT: ${{ secrets.APPLE_API_KEY_CONTENT }}
          KEY: ${{ secrets.APPLE_API_KEY }}
        run: |
          mkdir -p "$HOME/private_keys"
          printf '%s' "$CONTENT" > "$HOME/private_keys/AuthKey_$KEY.p8"
          echo "APPLE_API_KEY_PATH=$HOME/private_keys/AuthKey_$KEY.p8" >> "$GITHUB_ENV"
```

**macOS.** Give the step "Build the application and the disk image" the variables `APPLE_CERTIFICATE`, `APPLE_CERTIFICATE_PASSWORD`, `APPLE_SIGNING_IDENTITY`, `APPLE_API_ISSUER` and `APPLE_API_KEY`. The identity replaces the `-` of the configuration. Tauri then signs, sends the application to Apple for notarisation and attaches the ticket. Check in a further step:

```bash
spctl --assess --type execute --verbose "Cartesian.app"     # expected: accepted, source=Notarized Developer ID
xcrun stapler validate "Cartesian.app"
```

**iOS.** Set `APPLE_DEVELOPMENT_TEAM` for the step that generates the project. Replace the step "Build for devices" by:

```yaml
      - name: Build and sign for the App Store
        env:
          IOS_CERTIFICATE: ${{ secrets.IOS_CERTIFICATE }}
          IOS_CERTIFICATE_PASSWORD: ${{ secrets.IOS_CERTIFICATE_PASSWORD }}
          IOS_MOBILE_PROVISION: ${{ secrets.IOS_MOBILE_PROVISION }}
          APPLE_DEVELOPMENT_TEAM: ${{ secrets.APPLE_DEVELOPMENT_TEAM }}
        run: npm run tauri ios build -- --ci --target aarch64 --export-method app-store-connect

      - name: Upload to App Store Connect
        env:
          KEY: ${{ secrets.APPLE_API_KEY }}
          ISSUER: ${{ secrets.APPLE_API_ISSUER }}
        run: |
          ipa=$(find src-tauri/gen/apple/build -name "*.ipa" | head -1)
          xcrun altool --upload-app --type ios --file "$ipa" --apiKey "$KEY" --apiIssuer "$ISSUER"
```

Every upload needs a higher build number: add `--build-number ${{ github.run_number }}` to the build.

## 8. TestFlight

1. Create the application at <https://appstoreconnect.apple.com/apps> with the identifier of step 2, before the first upload.
2. After the upload, wait until the build is processed, then add testers under "TestFlight". Internal testers of your team need no review by Apple; external ones do.
3. The question about encryption is already answered in `src-tauri/Info.ios.plist`: the application contains none of its own.
4. For the App Store itself a privacy text and pictures of the screens are also required. The correct answer to the questions about data is "Data not collected".

The Mac App Store needs an "Apple Distribution" certificate and the sandbox. Neither is prepared here; the download with a Developer ID does not need them.

## Without a membership

With a free Apple account and a Mac, Xcode can install the application on an own iPhone for seven days: run the steps of the job `ios` up to the project, open it with `npm run tauri ios build -- --open`, choose the personal team under "Signing & Capabilities", and start it on the connected phone. The identifier may have to be changed if Apple reports it as taken.
