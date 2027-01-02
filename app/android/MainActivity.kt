package __PACKAGE__

import android.content.res.Configuration
import android.graphics.Color
import android.os.Bundle
import android.view.View
import android.webkit.WebView
import androidx.activity.OnBackPressedCallback
import androidx.activity.SystemBarStyle
import androidx.activity.enableEdgeToEdge
import androidx.core.graphics.Insets
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat

// Written by app/scripts/android-prepare.mjs from app/android/MainActivity.kt.
class MainActivity : TauriActivity() {
  /** Whether the page is dark, once it has said so. Until then the bars follow the system, as the first picture does. */
  private var pageIsDark: Boolean? = null
  private var page: WebView? = null

  override fun onCreate(savedInstanceState: Bundle?) {
    showBars()
    super.onCreate(savedInstanceState)
    // The page gets the part of the window that neither the bars of the system nor a cutout nor the keyboard cover.
    // Web views tell a page about bars only since version 136 and about the keyboard since 139.
    val covering = WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout() or WindowInsetsCompat.Type.ime()
    ViewCompat.setOnApplyWindowInsetsListener(content()) { view, insets ->
      val covered = insets.getInsets(covering)
      view.setPadding(covered.left, covered.top, covered.right, covered.bottom)
      // The web view learns that nothing is left to do. If the insets were consumed, it would keep former ones.
      WindowInsetsCompat.Builder(insets).setInsets(covering, Insets.NONE).build()
    }
    // Back belongs to the application from the first moment to the last, and nobody has to register for it: the page
    // once did, and a start on which that failed let the system leave with something open.
    onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
      override fun handleOnBackPressed() = back()
    })
  }

  override fun onWebViewCreate(webView: WebView) {
    super.onWebViewCreate(webView)
    page = webView
  }

  /**
   * The page closes what was opened last and says whether there was anything (app/src/system/for-app.ts). If not, or if
   * it is not there yet, the application goes into the background, where the work with its history stays in memory.
   */
  private fun back() {
    val page = page ?: return leave()
    page.evaluateJavascript("window.cartesianBack ? window.cartesianBack() : false") { closed -> if (closed != "true") leave() }
  }

  private fun leave() {
    moveTaskToBack(true)
  }

  /** Called by the page through the command `set_look` (src-tauri/src/look.rs), on the thread of the window. */
  fun showLook(dark: Boolean, ground: Int) {
    pageIsDark = dark
    content().setBackgroundColor(ground)
    showBars()
  }

  override fun onConfigurationChanged(newConfig: Configuration) {
    super.onConfigurationChanged(newConfig)
    showBars()
  }

  private fun content(): View = findViewById<View>(android.R.id.content)!!

  /** Clock, symbols and navigation bar: dark on a light page and light on a dark one, whatever the system prefers. */
  private fun showBars() {
    val dark = pageIsDark
      ?: ((resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES)
    enableEdgeToEdge(
      SystemBarStyle.auto(Color.TRANSPARENT, Color.TRANSPARENT) { dark },
      // Behind the three buttons of old systems; the values are those of the library.
      SystemBarStyle.auto(Color.argb(0xe6, 0xff, 0xff, 0xff), Color.argb(0x80, 0x1b, 0x1b, 0x1b)) { dark }
    )
  }
}
