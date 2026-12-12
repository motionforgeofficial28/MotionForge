MotionForge — Favicon & Language UI Fix
=======================================

This installer fixes the previous language-UI patch failure by NOT editing
web/app.js. The current translation logic and languageSelect event handler are
left untouched.

Changes:
- Sets the favicon to the requested Logo/Favicon.png raw GitHub URL.
- Replaces the language selector wrapper while preserving the existing
  #languageSelect ID and the English / Bahasa Indonesia options.
- Adds a polished responsive language selector style to web/styles.css.
- Bumps the stylesheet query string to refresh static hosting caches.
- Creates a timestamped backup and automatically rolls back on failure.

Install:
1. Extract this ZIP into the MotionForge project root (the folder containing
   the web directory).
2. Open PowerShell in that project root.
3. Run:
   powershell -ExecutionPolicy Bypass -File .\Apply-MotionForge-Language-UI.ps1
4. Confirm the success message.
5. Commit and push the frontend changes:
   git add web/index.html web/styles.css
   git commit -m "Polish language picker and update favicon"
   git push origin main
6. Hard refresh the website with Ctrl+F5.

No Docker rebuild is needed. No changes are made to the rendering backend,
translation strings, or language preference storage.
