"use client";

import { type PointerEvent, useEffect, useRef, useState } from "react";

import { HitArea } from "@/components/play/bar/BarScreen";
import { BAR_INK } from "@/components/play/bar/ink";
import { PixelText } from "@/components/play/bar/PixelText";
import { Sprite } from "@/components/play/bar/Sprite";
import type { BarSound } from "@/components/play/bar/useBarSound";
import { copy } from "@/i18n";
import { type BarSettings, gainOf, knobX, percentOf, SLIDER, stepVolume, VOLUME_STEPS, volumeAt } from "@/lib/barSettings";

const t = copy.bar.settings;

/** The settings frame over the guest window. */
const FRAME = { x: 95, y: 47, width: 258, height: 200 };
/** Where the sliders start, from the box's left. */
const SLIDE_X = FRAME.x + 39;
/** Each slider: its word over it, and where it is (the original's). */
const SLIDERS = {
  music: { labelY: FRAME.y + 42, slide: "set_bgm_slide", y: FRAME.y + 61 },
  sfx: { labelY: FRAME.y + 88, slide: "set_sfx_slide", y: FRAME.y + 107 },
} as const;
/** The knob, a pixel over the slider each way. */
const KNOB = { width: SLIDER.knobWidth, height: SLIDER.knobHeight };
/** The groove's hit area: from the end of 「−」 to the start of 「+」. */
const GROOVE_WIDTH = SLIDER.width - 2 * SLIDER.end;
/** 「扫描线 On/Off」 under 「图像」 (the two images are not as wide), and the white bar behind it under
 * the mouse (the original's). */
const SCAN = {
  x: FRAME.x + 38,
  y: FRAME.y + 162,
  bar: { x: FRAME.x + 31, y: FRAME.y + 160, width: 174, height: 22 },
};
/** A slider that cannot be set is drawn faint. */
const FAINT = 0.35;

function Slider({
  which,
  value,
  isEnabled,
  onChange,
}: {
  which: keyof typeof SLIDERS;
  value: number;
  isEnabled: boolean;
  onChange: (value: number) => void;
}) {
  const at = SLIDERS[which];
  const name = t[which];
  const groove = useRef<HTMLDivElement>(null);
  const dim = isEnabled ? undefined : { opacity: FAINT };
  /** The volume under the pointer, from where it is over the groove's hit area. */
  const volumeUnder = (e: PointerEvent) => {
    const rect = groove.current!.getBoundingClientRect();
    return volumeAt(SLIDER.end + ((e.clientX - rect.left) / rect.width) * GROOVE_WIDTH);
  };
  return (
    <>
      <PixelText x={SLIDE_X} y={at.labelY} runs={name} color={isEnabled ? BAR_INK.text : BAR_INK.off} />
      <Sprite name={at.slide} x={SLIDE_X} y={at.y} width={SLIDER.width} height={SLIDER.height} style={dim} />
      <Sprite name="set_knob" x={SLIDE_X + knobX(value)} y={at.y - 1} {...KNOB} style={dim} />
      {isEnabled && (
        <>
          <HitArea x={SLIDE_X} y={at.y} width={SLIDER.end} height={SLIDER.height} label={t.quieter(name)} onClick={() => onChange(stepVolume(value, -1))} />
          <HitArea
            x={SLIDE_X + SLIDER.width - SLIDER.end}
            y={at.y}
            width={SLIDER.end}
            height={SLIDER.height}
            label={t.louder(name)}
            onClick={() => onChange(stepVolume(value, 1))}
          />
          <div
            ref={groove}
            role="slider"
            tabIndex={0}
            aria-label={name}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={percentOf(value)}
            aria-valuetext={t.volume(name, percentOf(value))}
            className="bar-hit absolute"
            style={{ left: SLIDE_X + SLIDER.end, top: at.y - 1, width: GROOVE_WIDTH, height: KNOB.height }}
            onPointerDown={(e) => {
              e.currentTarget.setPointerCapture(e.pointerId);
              onChange(volumeUnder(e));
            }}
            onPointerMove={(e) => {
              if (e.currentTarget.hasPointerCapture(e.pointerId)) onChange(volumeUnder(e));
            }}
            onKeyDown={(e) => {
              const by = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, Home: -VOLUME_STEPS, End: VOLUME_STEPS }[e.key];
              if (by === undefined) return;
              e.preventDefault();
              onChange(stepVolume(value, by));
            }}
          />
        </>
      )}
    </>
  );
}

/**
 * 设置框（.scratch/bar-room 票 14）：原版中文版的设置框，裁掉「全屏」「窗口化」两行，盖在客人窗上。
 * 「声音」下面背景音乐（橙）、音效（蓝）两条原版的滑条：两头 −/+ 一次 10%，点滑条、拖滑块都行。改不了背景音乐音量的浏览器
 * （`canSetMusic`：iPhone 的 Safari）那一条淡着、点不动；取不到音频（`hasAudio`）时两条都是。
 * 「图像」下面「扫描线 On/Off」（随当前语言显示，鼠标停在上面时反白），点了切换。
 * 点框外、按 Esc 关上（`onClose`）；侧边菜单在框外，再点「设置」也是点在框外。改了就交给 `onChange`，音量当场起作用；
 * 音效调了响一声 `buttonclick`，听得出多响。
 */
export function BarSettingsBox({
  settings,
  hasAudio,
  canSetMusic,
  sound,
  onChange,
  onClose,
}: {
  settings: BarSettings;
  hasAudio: boolean;
  canSetMusic: boolean;
  sound: BarSound;
  onChange: (patch: Partial<BarSettings>) => void;
  onClose: () => void;
}) {
  const [isHovered, setHovered] = useState(false);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  const { play, setVolume } = sound;
  return (
    <>
      <HitArea x={0} y={0} width={640} height={360} label={t.close} onClick={onClose} />
      {/* 框里点空白处不关。 */}
      <div className="absolute" style={{ left: FRAME.x, top: FRAME.y, width: FRAME.width, height: FRAME.height, background: BAR_INK.black, border: `2px solid ${BAR_INK.paper}` }} />
      <PixelText x={SLIDE_X} y={FRAME.y + 16} runs={copy.bar.book.sound} />
      <PixelText x={SLIDE_X} y={FRAME.y + 132} runs={copy.bar.book.display} />
      <Slider
        which="music"
        value={settings.music}
        isEnabled={hasAudio && canSetMusic}
        onChange={(music) => music !== settings.music && onChange({ music })}
      />
      <Slider
        which="sfx"
        value={settings.sfx}
        isEnabled={hasAudio}
        onChange={(sfx) => {
          if (sfx === settings.sfx) return;
          onChange({ sfx });
          // 先把增益改好再响，听到的就是新的音量。
          setVolume(gainOf(sfx));
          play("buttonclick");
        }}
      />
      {isHovered && <Sprite name="set_hover" {...SCAN.bar} />}
      <PixelText x={SCAN.x} y={SCAN.y} runs={settings.scanlines ? copy.bar.book.scanOn : copy.bar.book.scanOff} color={isHovered ? BAR_INK.black : BAR_INK.text} label="" />
      <button
        type="button"
        aria-label={t.scanlines}
        aria-pressed={settings.scanlines}
        className="bar-hit absolute"
        style={{ left: SCAN.bar.x, top: SCAN.bar.y, width: SCAN.bar.width, height: SCAN.bar.height }}
        onPointerEnter={(e) => setHovered(e.pointerType === "mouse")}
        onPointerLeave={() => setHovered(false)}
        onClick={() => {
          onChange({ scanlines: !settings.scanlines });
          play("buttonclick");
        }}
      />
    </>
  );
}
