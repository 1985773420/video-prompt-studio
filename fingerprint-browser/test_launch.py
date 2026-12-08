import os
import os
_FB = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "fingerprint-browser")
_JOB3 = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "video-jobs", "job-3")
os.environ.setdefault("XDG_CACHE_HOME", _FB + "/cache")
os.environ.setdefault("TMPDIR", _FB + "/tmp")
from camoufox.sync_api import Camoufox

with Camoufox(headless=True) as browser:
    ctx = browser.new_context(ignore_https_errors=True)
    page = ctx.new_page()
    page.goto("https://example.com", timeout=30000)
    print("TITLE:", page.title())
    print("UA:", page.evaluate("navigator.userAgent"))
    print("PLATFORM:", page.evaluate("navigator.platform"))
    print("LANG:", page.evaluate("navigator.language"))
    print("TZ:", page.evaluate("Intl.DateTimeFormat().resolvedOptions().timeZone"))
    print("WEBGL:", page.evaluate("(()=>{const c=document.createElement('canvas');const g=c.getContext('webgl');if(!g) return 'no-webgl';const e=g.getExtension('WEBGL_debug_renderer_info');return e?g.getParameter(e.UNMASKED_RENDERER_WEBGL):'hidden'})()"))
    page.goto("https://ifconfig.me/ip", timeout=30000)
    print("EXIT_IP:", page.inner_text("body").strip())
print("OK")
