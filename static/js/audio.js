/**
 * Theater audio manager for Gobo & Gel.
 * Plays per-play long stereo looping soundtracks with smooth fade-in / fade-out
 * crossfades during curtain transitions, plus warm mechanical booth SFX.
 */

const AUDIO_VER = "v2";

const SFX_FILES = {
  switch: `static/assets/audio/sfx_switch.wav?${AUDIO_VER}`,
  rail: `static/assets/audio/sfx_rail.wav?${AUDIO_VER}`,
  slot: `static/assets/audio/sfx_gobo_slot.wav?${AUDIO_VER}`,
  flip: `static/assets/audio/sfx_gobo_flip.wav?${AUDIO_VER}`,
  blackout: `static/assets/audio/sfx_blackout.wav?${AUDIO_VER}`,
  curtain: `static/assets/audio/sfx_curtain_up.wav?${AUDIO_VER}`,
};

export class TheaterAudio {
  constructor() {
    this.muted = false;
    this.musicVolume = 0.36;
    this.sfxVolume = 0.50;
    this.currentTrackUrl = null;
    this.musicEl = null;
    this.fadeInterval = null;
    this.unlocked = false;
    this.sfxPool = {};
    for (const [key, url] of Object.entries(SFX_FILES)) {
      const a = new Audio(url);
      a.preload = "auto";
      this.sfxPool[key] = a;
    }
  }

  unlock() {
    if (this.unlocked) return;
    this.unlocked = true;
    if (this.musicEl && !this.muted && this.musicEl.paused) {
      this._fadeIn(this.musicEl, 700);
    }
  }

  _versionedUrl(url) {
    if (!url) return null;
    return url.includes("?") ? `${url}&${AUDIO_VER}` : `${url}?${AUDIO_VER}`;
  }

  _fadeOutAndStop(el, durationMs = 550) {
    if (!el) return;
    const startVol = el.volume;
    const steps = 16;
    let step = 0;
    const timer = setInterval(() => {
      step += 1;
      const t = Math.min(1, step / steps);
      el.volume = Math.max(0, startVol * (1 - t));
      if (t >= 1) {
        clearInterval(timer);
        el.pause();
        el.currentTime = 0;
      }
    }, durationMs / steps);
  }

  _fadeIn(el, durationMs = 800) {
    if (!el) return;
    if (this.fadeInterval) {
      clearInterval(this.fadeInterval);
      this.fadeInterval = null;
    }
    el.volume = 0;
    el.play().catch(() => {});
    const target = this.muted ? 0 : this.musicVolume;
    const steps = 20;
    let step = 0;
    this.fadeInterval = setInterval(() => {
      step += 1;
      const t = Math.min(1, step / steps);
      if (this.musicEl !== el) {
        clearInterval(this.fadeInterval);
        this.fadeInterval = null;
        return;
      }
      el.volume = this.muted ? 0 : target * t;
      if (t >= 1) {
        clearInterval(this.fadeInterval);
        this.fadeInterval = null;
      }
    }, durationMs / steps);
  }

  setMusic(url) {
    const versioned = this._versionedUrl(url);
    if (!versioned || this.currentTrackUrl === versioned) {
      if (this.musicEl && !this.muted && this.unlocked && this.musicEl.paused) {
        this._fadeIn(this.musicEl, 650);
      }
      return;
    }
    const prev = this.musicEl;
    if (prev) {
      this._fadeOutAndStop(prev, 520);
    }
    this.currentTrackUrl = versioned;
    const el = new Audio(versioned);
    el.loop = true;
    el.volume = 0;
    this.musicEl = el;
    if (this.unlocked && !this.muted) {
      this._fadeIn(el, 850);
    }
  }

  stopMusic() {
    if (this.musicEl) {
      this._fadeOutAndStop(this.musicEl, 400);
      this.musicEl = null;
    }
    this.currentTrackUrl = null;
  }

  toggleMute() {
    this.muted = !this.muted;
    if (this.musicEl) {
      if (this.muted) {
        this.musicEl.volume = 0;
      } else if (this.unlocked) {
        if (this.musicEl.paused) {
          this._fadeIn(this.musicEl, 450);
        } else {
          this.musicEl.volume = this.musicVolume;
        }
      }
    }
    return this.muted;
  }

  playSfx(name) {
    if (this.muted) return;
    const base = this.sfxPool[name];
    if (!base) return;
    try {
      const clone = base.cloneNode();
      clone.volume = name === "curtain" ? 0.65 : this.sfxVolume;
      clone.play().catch(() => {});
    } catch {
      // Ignore autoplay blocks prior to first interaction
    }
  }
}
