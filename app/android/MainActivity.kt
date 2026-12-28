package __PACKAGE__

import android.content.res.Configuration
import android.graphics.Color
import android.os.Bundle
import android.view.View
import androidx.activity.SystemBarStyle
import androidx.activity.enableEdgeToEdge
import androidx.core.graphics.Insets
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat

// Written by app/scripts/android-prepare.mjs from app/android/MainActivity.kt.
class MainActivity : TauriActivity() {
  /** Whether the page is dark, once it has said so. Until then the bars follow the system, as the first picture does. */
  private var pageIsDark: Boolean? = null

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
  }

  /** Called by the page through the command `set_look` (src-tauri/src/look.rs), on the thread of the window. */
  fun showLook(dark: Boolean, ground: Int) {
    pageIsDark = dark
    content().setBackgroundColor(ground)
    showBars()
  }

  /** Called by the page through the command `leave`, for Back with nothing open. */
  fun leave() {
    moveTaskToBack(true)
  }

  override fun onConfigurationChanged(newConfig: Configuration) {
    super.onConfigurationChanged(newConfig)
    showBars()
  }

  /**
   * The system calls this at the end of a Back that the page has not taken, as before it is there. Newer versions put an application
   * into the background instead, but only one that was started from the home screen. The work with its history stays
   * in memory in every case this way.
   */
  override fun finishAfterTransition() {
    if (!isTaskRoot || !moveTaskToBack(true)) super.finishAfterTransition()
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
