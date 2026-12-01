"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Image from "next/image";
import type {
  CSSProperties,
  KeyboardEvent as ReactKeyboardEvent,
  PointerEvent as ReactPointerEvent,
  Ref,
} from "react";
import { contrastRatio } from "wcag-contrast-utils";
import "./history.css";

const API_URL = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");
type FontFamily =
  | "Arial"
  | "Calibri"
  | "Cambria"
  | "Candara"
  | "Comic Sans MS"
  | "Consolas"
  | "Constantia"
  | "Corbel"
  | "Courier New"
  | "Franklin Gothic Medium"
  | "Georgia"
  | "Impact"
  | "Segoe UI"
  | "Times New Roman"
  | "Verdana";
type AspectRatio = "16:9" | "9:16" | "1:1";
type VideoResolution = "480p" | "720p" | "1080p" | "1440p" | "2160p";
type SceneLayout =
  | "full_screen_overlay"
  | "split_left"
  | "split_right"
  | "image_top"
  | "image_bottom"
  | "square_stack"
  | "square_split_left"
  | "square_split_right"
  | "square_split_cards"
  | "landscape_split_left"
  | "landscape_split_right"
  | "landscape_image_banner"
  | "landscape_split_cards"
  | "portrait_stack"
  | "portrait_split_cards"
  | "portrait_image_text_rows";
type FrameBounds = { x: number; y: number; width: number; height: number };
type FrameCrop = { zoom: number; x: number; y: number };
type FrameElement = "image" | "text";
type FrameGestureMode = "move" | "resize" | "crop";
const DEFAULT_FRAME_CROP: FrameCrop = { zoom: 1, x: 0, y: 0 };
const DEFAULT_FRAME_BOUNDS: Record<SceneLayout, { image: FrameBounds; text: FrameBounds }> = {
  full_screen_overlay: {
    image: { x: 0, y: 0, width: 1, height: 1 },
    text: { x: 0.1, y: 0.28, width: 0.8, height: 0.44 },
  },
  split_left: {
    image: { x: 0, y: 0, width: 0.55, height: 1 },
    text: { x: 0.55, y: 0, width: 0.45, height: 1 },
  },
  split_right: {
    image: { x: 0.45, y: 0, width: 0.55, height: 1 },
    text: { x: 0, y: 0, width: 0.45, height: 1 },
  },
  image_top: {
    image: { x: 0, y: 0, width: 1, height: 0.55 },
    text: { x: 0, y: 0.55, width: 1, height: 0.45 },
  },
  image_bottom: {
    image: { x: 0, y: 0.45, width: 1, height: 0.55 },
    text: { x: 0, y: 0, width: 1, height: 0.45 },
  },
  square_stack: {
    image: { x: 0, y: 0, width: 1, height: 0.5 },
    text: { x: 0, y: 0.5, width: 1, height: 0.5 },
  },
  square_split_left: {
    image: { x: 0, y: 0, width: 0.52, height: 1 },
    text: { x: 0.52, y: 0, width: 0.48, height: 1 },
  },
  square_split_right: {
    image: { x: 0.48, y: 0, width: 0.52, height: 1 },
    text: { x: 0, y: 0, width: 0.48, height: 1 },
  },
  square_split_cards: {
    image: { x: 0, y: 0, width: 0.54, height: 1 },
    text: { x: 0.56, y: 0.07, width: 0.41, height: 0.86 },
  },
  landscape_split_left: {
    image: { x: 0, y: 0, width: 0.6, height: 1 },
    text: { x: 0.6, y: 0, width: 0.4, height: 1 },
  },
  landscape_split_right: {
    image: { x: 0.4, y: 0, width: 0.6, height: 1 },
    text: { x: 0, y: 0, width: 0.4, height: 1 },
  },
  landscape_image_banner: {
    image: { x: 0, y: 0, width: 1, height: 0.56 },
    text: { x: 0.03, y: 0.59, width: 0.94, height: 0.38 },
  },
  landscape_split_cards: {
    image: { x: 0, y: 0, width: 0.43, height: 1 },
    text: { x: 0.46, y: 0.06, width: 0.51, height: 0.88 },
  },
  portrait_stack: {
    image: { x: 0, y: 0, width: 1, height: 0.48 },
    text: { x: 0, y: 0.48, width: 1, height: 0.52 },
  },
  portrait_split_cards: {
    image: { x: 0, y: 0, width: 1, height: 0.43 },
    text: { x: 0.04, y: 0.47, width: 0.92, height: 0.5 },
  },
  portrait_image_text_rows: {
    image: { x: 0, y: 0, width: 0.4, height: 1 },
    text: { x: 0.4, y: 0, width: 0.6, height: 1 },
  },
};
const LAYOUT_OPTIONS_BY_ASPECT_RATIO: Record<AspectRatio, { value: SceneLayout; label: string }[]> = {
  "1:1": [
    { value: "full_screen_overlay", label: "Full-bleed image with text overlay" },
    { value: "square_stack", label: "Image above full-width text" },
    { value: "square_split_left", label: "Image left, text right" },
    { value: "square_split_right", label: "Text left, image right" },
    { value: "square_split_cards", label: "Image block with a text card" },
  ],
  "16:9": [
    { value: "full_screen_overlay", label: "Full-bleed image with text overlay" },
    { value: "landscape_split_left", label: "Large image left, text right" },
    { value: "landscape_split_right", label: "Text left, large image right" },
    { value: "landscape_image_banner", label: "Wide image banner with text below" },
    { value: "landscape_split_cards", label: "Image panel with stacked text cards" },
  ],
  "9:16": [
    { value: "full_screen_overlay", label: "Full-bleed image with text overlay" },
    { value: "portrait_stack", label: "Image above full-width text" },
    { value: "portrait_split_cards", label: "Image with a separate text card" },
    { value: "portrait_image_text_rows", label: "Image left, stacked text right" },
  ],
};
const PREVIEW_SIZE_BY_ASPECT_RATIO: Record<AspectRatio, { width: number; height: number; maxWidth: number; scale: number }> = {
  "16:9": { width: 16, height: 9, maxWidth: 640, scale: 0.2 },
  "9:16": { width: 9, height: 16, maxWidth: 203, scale: 0.19 },
  "1:1": { width: 1, height: 1, maxWidth: 360, scale: 1 / 3 },
};
function isAspectRatio(value: string | undefined): value is AspectRatio {
  return value === "16:9" || value === "9:16" || value === "1:1";
}
function isVideoResolution(value: string | undefined): value is VideoResolution {
  return value === "480p" || value === "720p" || value === "1080p" || value === "1440p" || value === "2160p";
}
function getDefaultBounds(layout: SceneLayout, element: FrameElement): FrameBounds {
  return DEFAULT_FRAME_BOUNDS[layout][element];
}
function boundsStyle(bounds: FrameBounds): CSSProperties {
  return {
    left: `${bounds.x * 100}%`,
    top: `${bounds.y * 100}%`,
    right: "auto",
    bottom: "auto",
    width: `${bounds.width * 100}%`,
    height: `${bounds.height * 100}%`,
  };
}

type FrameCanvasProps = {
  scene: Scene;
  imageUrl: string;
  aspectRatio: AspectRatio;
  palette: Palette;
  headerFontFamily: FontFamily;
  headerTextSize: number;
  contentFontFamily: FontFamily;
  contentTextSize: number;
  large?: boolean;
  interactive?: boolean;
  cropMode?: boolean;
  selectedElement?: FrameElement | null;
  canvasRef?: Ref<HTMLDivElement>;
  onElementPointerDown?: (
    event: ReactPointerEvent<HTMLElement>,
    element: FrameElement,
    mode: FrameGestureMode,
  ) => void;
  onCanvasPointerMove?: (event: ReactPointerEvent<HTMLDivElement>) => void;
  onCanvasPointerUp?: (event: ReactPointerEvent<HTMLDivElement>) => void;
  onTextChange?: (field: "title" | "caption" | "points", value: string, pointIndex?: number) => void;
};

function InlineFrameText({
  value,
  label,
  editable,
  multiline = false,
  style,
  className,
  onSave,
}: {
  value: string;
  label: string;
  editable: boolean;
  multiline?: boolean;
  style: CSSProperties;
  className: string;
  onSave: (value: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const editorRef = useRef<HTMLSpanElement>(null);
  const cancelEdit = useRef(false);

  useEffect(() => {
    if (!editing || !editorRef.current) return;
    editorRef.current.focus();
    const range = document.createRange();
    range.selectNodeContents(editorRef.current);
    range.collapse(false);
    const selection = window.getSelection();
    selection?.removeAllRanges();
    selection?.addRange(range);
  }, [editing]);

  return (
    <span
      ref={editorRef}
      className={`${className}${editing ? " frame-inline-editor" : ""}`}
      style={style}
      title={editable ? "Double-click to edit" : undefined}
      contentEditable={editing ? "plaintext-only" : false}
      suppressContentEditableWarning
      role={editing ? "textbox" : undefined}
      aria-label={editing ? label : undefined}
      aria-multiline={editing ? multiline : undefined}
      onBlur={(event) => {
        if (!editing) return;
        if (!cancelEdit.current) {
          const text = multiline ? event.currentTarget.innerText : event.currentTarget.textContent || "";
          onSave(text.replace(/\r?\n$/, ""));
        }
        cancelEdit.current = false;
        setEditing(false);
      }}
      onKeyDown={(event: ReactKeyboardEvent<HTMLSpanElement>) => {
        if (event.key === "Escape") {
          event.preventDefault();
          cancelEdit.current = true;
          event.currentTarget.textContent = value;
          event.currentTarget.blur();
        } else if (event.key === "Enter" && (!multiline || event.ctrlKey || event.metaKey)) {
          event.preventDefault();
          event.currentTarget.blur();
        }
      }}
      onPointerDown={(event) => {
        if (editing) event.stopPropagation();
      }}
      onDoubleClick={editable ? (event) => {
        event.preventDefault();
        event.stopPropagation();
        cancelEdit.current = false;
        setEditing(true);
      } : undefined}
    >
      {value}
    </span>
  );
}

function FrameCanvas({
  scene,
  imageUrl,
  aspectRatio,
  palette,
  headerFontFamily,
  headerTextSize,
  contentFontFamily,
  contentTextSize,
  large = false,
  interactive = false,
  cropMode = false,
  selectedElement = null,
  canvasRef,
  onElementPointerDown,
  onCanvasPointerMove,
  onCanvasPointerUp,
  onTextChange,
}: FrameCanvasProps) {
  const previewSize = PREVIEW_SIZE_BY_ASPECT_RATIO[aspectRatio];
  const layout = scene.image_filename ? scene.layout : "full_screen_overlay";
  const isManualLayout = Boolean(scene.image_bounds || scene.text_bounds);
  const imageBounds = scene.image_bounds || getDefaultBounds(layout, "image");
  const textBounds = scene.text_bounds || getDefaultBounds(layout, "text");
  const imageCrop = scene.image_crop || DEFAULT_FRAME_CROP;
  const cropApplied = Boolean(scene.image_crop) || cropMode;
  const isSplitLayout = layout !== "full_screen_overlay";
  const isCardLayout = [
    "square_split_cards",
    "landscape_image_banner",
    "landscape_split_cards",
    "portrait_split_cards",
  ].includes(layout);
  const editorMaxWidth = aspectRatio === "9:16" ? 420 : aspectRatio === "1:1" ? 700 : 900;
  const fontScale = large
    ? previewSize.scale * (editorMaxWidth / previewSize.maxWidth)
    : previewSize.scale;
  const canvasStyle: CSSProperties = {
    aspectRatio: `${previewSize.width} / ${previewSize.height}`,
    maxWidth: large ? editorMaxWidth : previewSize.maxWidth,
    backgroundColor: palette.background,
    color: palette.text,
    borderColor: palette.accent,
    ...(large ? { width: `min(86vw, ${editorMaxWidth}px)` } : {}),
  };
  const textContents = (
    <>
      <InlineFrameText
        className="frame-inline-title"
        value={scene.title || "Scene title"}
        label="Edit scene title"
        editable={interactive}
        style={{
        fontFamily: FONT_FAMILY_STACKS[headerFontFamily],
        fontSize: `${Math.max(9, headerTextSize * fontScale)}px`,
        fontWeight: 700,
      }}
        onSave={(value) => onTextChange?.("title", value)}
      />
      {scene.caption && <InlineFrameText
        className="frame-inline-caption"
        value={scene.caption}
        label="Edit scene caption"
        editable={interactive}
        multiline
        style={{
        fontFamily: FONT_FAMILY_STACKS[contentFontFamily],
        fontSize: `${Math.max(8, contentTextSize * fontScale)}px`,
        color: palette.muted,
        opacity: 1,
      }}
        onSave={(value) => onTextChange?.("caption", value)}
      />}
      {scene.points.some(Boolean) && (
        <ul>{scene.points.map((point, pointIndex) => point ? (
          <li
            key={pointIndex}
            style={{
              fontFamily: FONT_FAMILY_STACKS[contentFontFamily],
              fontSize: `${Math.max(8, contentTextSize * fontScale)}px`,
              color: palette.text,
              opacity: 1,
            }}
          >
            <span className="scene-preview-bullet" style={{ backgroundColor: palette.accent }} aria-hidden="true" />
            <InlineFrameText
              className="frame-inline-point"
              value={point}
              label={`Edit supporting point ${pointIndex + 1}`}
              editable={interactive}
              style={{ fontFamily: FONT_FAMILY_STACKS[contentFontFamily] }}
              onSave={(value) => onTextChange?.("points", value, pointIndex)}
            />
          </li>
        ) : null)}</ul>
      )}
    </>
  );

  if (isManualLayout) {
    return (
      <div
        ref={canvasRef}
        className={`scene-preview scene-preview-manual${large ? " frame-editor-canvas" : ""}`}
        style={canvasStyle}
        onPointerMove={onCanvasPointerMove}
        onPointerUp={onCanvasPointerUp}
        onPointerCancel={onCanvasPointerUp}
      >
        {imageUrl && (
          <div
            className={`manual-frame-element manual-frame-image${interactive && selectedElement === "image" ? " selected" : ""}${cropMode ? " crop-mode" : ""}`}
            style={{ ...boundsStyle(imageBounds), touchAction: interactive ? "none" : "auto" }}
            onPointerDown={interactive ? (event) => onElementPointerDown?.(event, "image", cropMode ? "crop" : "move") : undefined}
          >
            <Image
              src={imageUrl}
              alt=""
              width={640}
              height={360}
              unoptimized
              style={{
                width: "100%",
                height: "100%",
                objectFit: cropApplied || layout === "full_screen_overlay" ? "cover" : "contain",
                objectPosition: `${50 + imageCrop.x * 50}% ${50 + imageCrop.y * 50}%`,
                transform: `translate(${-imageCrop.x * (imageCrop.zoom - 1) * 50}%, ${-imageCrop.y * (imageCrop.zoom - 1) * 50}%) scale(${imageCrop.zoom})`,
                transformOrigin: "center",
              }}
            />
            {interactive && !cropMode && (
              <button
                type="button"
                className="frame-resize-handle"
                aria-label="Resize image"
                onPointerDown={(event) => onElementPointerDown?.(event, "image", "resize")}
              />
            )}
          </div>
        )}
        {!imageUrl && <div className="scene-preview-empty">Designed text slide</div>}
        <div
          className={`scene-preview-copy manual-frame-element manual-frame-text${interactive && selectedElement === "text" ? " selected" : ""}`}
          style={{
            ...boundsStyle(textBounds),
            boxSizing: "border-box",
            display: "flex",
            flexDirection: "column",
            justifyContent: "center",
            transform: "none",
            overflow: "hidden",
            padding: "3%",
            backgroundColor: isSplitLayout ? palette.background : `${palette.background}E0`,
            border: isCardLayout ? `1px solid ${palette.accent}` : "1px solid transparent",
            touchAction: interactive ? "none" : "auto",
          }}
          onPointerDown={interactive ? (event) => onElementPointerDown?.(event, "text", "move") : undefined}
        >
          {textContents}
          {interactive && (
            <button
              type="button"
              className="frame-resize-handle"
              aria-label="Resize text box"
              onPointerDown={(event) => onElementPointerDown?.(event, "text", "resize")}
            />
          )}
        </div>
      </div>
    );
  }

  return (
    <div className={`scene-preview layout-${layout}`} style={canvasStyle}>
      {imageUrl
        ? <Image src={imageUrl} alt="" width={640} height={360} unoptimized />
        : <div className="scene-preview-empty">Designed text slide</div>}
      <div
        className="scene-preview-copy"
        style={{
          backgroundColor: isSplitLayout ? palette.background : `${palette.background}E0`,
          borderColor: isCardLayout ? palette.accent : "transparent",
        }}
      >
        {textContents}
      </div>
    </div>
  );
}
const FONT_FAMILIES: FontFamily[] = [
  "Arial",
  "Calibri",
  "Cambria",
  "Candara",
  "Comic Sans MS",
  "Consolas",
  "Constantia",
  "Corbel",
  "Courier New",
  "Franklin Gothic Medium",
  "Georgia",
  "Impact",
  "Segoe UI",
  "Times New Roman",
  "Verdana",
];
const FONT_FAMILY_STACKS: Record<FontFamily, string> = {
  Arial: "Arial, sans-serif",
  Calibri: "Calibri, Arial, sans-serif",
  Cambria: "Cambria, Georgia, serif",
  Candara: "Candara, Calibri, sans-serif",
  "Comic Sans MS": "'Comic Sans MS', cursive",
  Consolas: "Consolas, monospace",
  Constantia: "Constantia, Georgia, serif",
  Corbel: "Corbel, Arial, sans-serif",
  "Courier New": "'Courier New', monospace",
  "Franklin Gothic Medium": "'Franklin Gothic Medium', Arial, sans-serif",
  Georgia: "Georgia, serif",
  Impact: "Impact, sans-serif",
  "Segoe UI": "'Segoe UI', Arial, sans-serif",
  "Times New Roman": "'Times New Roman', serif",
  Verdana: "Verdana, sans-serif",
};

type ProductInput = {
  legacy?: boolean;
  product_name?: string;
  description?: string;
  features?: string[];
  target_audience?: string | null;
  video_duration_seconds?: number;
  video_style?: string;
  header_font_family?: FontFamily;
  header_text_size?: number;
  content_font_family?: FontFamily;
  content_text_size?: number;
  font_family?: FontFamily;
  text_size?: number;
  aspect_ratio?: AspectRatio;
  video_resolution?: VideoResolution;
  tone?: string;
  call_to_action?: string;
  image_files?: string[];
  image_urls?: string[];
  background_music?: boolean;
  background_music_filename?: string | null;
  voiceover?: boolean;
  palette?: Palette;
};

type Scene = {
  duration_seconds: number;
  image_filename: string | null;
  layout: SceneLayout;
  title: string;
  caption: string;
  points: string[];
  text_position: string;
  animation: string;
  image_animation?: string | null;
  text_animation?: string;
  transition?: string;
  narration: string;
  is_call_to_action?: boolean;
  image_bounds?: FrameBounds | null;
  text_bounds?: FrameBounds | null;
  image_crop?: FrameCrop | null;
};
type FrameGesture = {
  pointerId: number;
  sceneIndex: number;
  element: FrameElement;
  mode: FrameGestureMode;
  startX: number;
  startY: number;
  canvasWidth: number;
  canvasHeight: number;
  bounds: FrameBounds;
  crop: FrameCrop;
};

type Storyboard = {
  product_name: string;
  total_duration_seconds: number;
  scenes: Scene[];
};

type Palette = {
  background: string;
  accent: string;
  text: string;
  muted: string;
};

function getPaletteWarnings(palette: Palette): string[] {
  const warnings: string[] = [];
  const titleContrast = contrastRatio(palette.text, palette.background);
  const captionContrast = contrastRatio(palette.muted, palette.background);
  const accentContrast = contrastRatio(palette.accent, palette.background);

  if (titleContrast < 3) {
    warnings.push(`Title text contrast is ${titleContrast.toFixed(2)}:1; WCAG AA recommends at least 3:1 for large text.`);
  }
  if (captionContrast < 4.5) {
    warnings.push(`Caption text contrast is ${captionContrast.toFixed(2)}:1; WCAG AA recommends at least 4.5:1 for normal text.`);
  }
  if (accentContrast < 3) {
    warnings.push(`Accent/background contrast is ${accentContrast.toFixed(2)}:1; WCAG recommends at least 3:1 for meaningful non-text elements.`);
  }

  const foregroundColors: { label: string; value: string }[] = [
    { label: "Accent", value: palette.accent },
    { label: "Title text", value: palette.text },
    { label: "Caption text", value: palette.muted },
  ];
  for (let first = 0; first < foregroundColors.length; first += 1) {
    for (let second = first + 1; second < foregroundColors.length; second += 1) {
      const colorA = foregroundColors[first];
      const colorB = foregroundColors[second];
      const channelsA = [1, 3, 5].map((start) => Number.parseInt(colorA.value.slice(start, start + 2), 16));
      const channelsB = [1, 3, 5].map((start) => Number.parseInt(colorB.value.slice(start, start + 2), 16));
      const distance = Math.sqrt(channelsA.reduce((sum, channel, index) => sum + (channel - channelsB[index]) ** 2, 0));
      if (distance < 32) {
        warnings.push(`${colorA.label} and ${colorB.label} colors are very similar; they may be hard to distinguish.`);
      }
    }
  }

  return warnings;
}

type HistoryEntry = {
  id: string;
  display_name: string;
  product_name: string;
  video_filename: string;
  video_url: string;
  created_at: string;
  duration_seconds: number;
  aspect_ratio: string;
  input_data: ProductInput;
  storyboard?: Storyboard | null;
};

async function readApiError(response: Response, fallback: string) {
  const body = await response.json().catch(() => ({}));
  return typeof body.detail === "string" ? body.detail : fallback;
}

function getVideoUrl(path: string) {
  if (!path) return "";
  if (/^https?:\/\//i.test(path)) return path;
  return `${API_URL}${path.startsWith("/") ? "" : "/"}${path}`;
}

function getImageUrl(filename: string) {
  return `${API_URL}/images/${encodeURIComponent(filename)}`;
}

export default function Home() {
  const [productName, setProductName] = useState("");
  const [description, setDescription] = useState("");
  const [features, setFeatures] = useState("");
  const [targetAudience, setTargetAudience] = useState("");
  const [callToAction, setCallToAction] = useState("");

  const [progressStage, setProgressStage] = useState("");
  const [progressStatus, setProgressStatus] = useState<"idle" | "loading" | "completed">("idle");
  const [progressPercent, setProgressPercent] = useState(0);
  const [generationId, setGenerationId] = useState<string | null>(null);
  const [duration, setDuration] = useState(20);
  const [style, setStyle] = useState("Modern");
  const [headerFontFamily, setHeaderFontFamily] = useState<FontFamily>("Arial");
  const [headerTextSize, setHeaderTextSize] = useState(62);
  const [contentFontFamily, setContentFontFamily] = useState<FontFamily>("Arial");
  const [contentTextSize, setContentTextSize] = useState(28);
  const [formStep, setFormStep] = useState<1 | 2>(1);
  const [aspectRatio, setAspectRatio] = useState<AspectRatio>("16:9");
  const [videoResolution, setVideoResolution] = useState<VideoResolution>("1080p");
  const [tone, setTone] = useState("Professional");
  const [backgroundMusic, setBackgroundMusic] = useState(true);
  const [audioSource, setAudioSource] = useState<"builtin" | "upload">("builtin");
  const [audioFile, setAudioFile] = useState<File | null>(null);
  const [voiceover, setVoiceover] = useState(true);
  const [images, setImages] = useState<File[]>([]);
  const [phase, setPhase] = useState<"create" | "review">("create");
  const [draftProduct, setDraftProduct] = useState<ProductInput | null>(null);
  const [storyboard, setStoryboard] = useState<Storyboard | null>(null);
  const [editingSceneIndex, setEditingSceneIndex] = useState<number | null>(null);
  const [selectedFrameElement, setSelectedFrameElement] = useState<FrameElement | null>(null);
  const [cropMode, setCropMode] = useState(false);
  const [frameGesture, setFrameGesture] = useState<FrameGesture | null>(null);
  const frameCanvasRef = useRef<HTMLDivElement>(null);
  const [palette, setPalette] = useState<Palette>({
    background: "#111927",
    accent: "#4B91DC",
    text: "#FAFCFF",
    muted: "#DAE2EB",
  });
  const [imagePreviewUrls, setImagePreviewUrls] = useState<Record<string, string>>({});
  const [manualNarration, setManualNarration] = useState<Record<number, boolean>>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const [history, setHistory] = useState<HistoryEntry[]>([]);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [historyError, setHistoryError] = useState("");
  const [selectedEntryId, setSelectedEntryId] = useState<string | null>(null);
  const [editingHistoryEntryId, setEditingHistoryEntryId] = useState<string | null>(null);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [renameError, setRenameError] = useState("");

  const selectedEntry = history.find((entry) => entry.id === selectedEntryId) || null;
  // Approximate visual guideline only; this never blocks image uploads or generation.
  const recommendedImageCount = Math.max(1, Math.ceil(duration / 5));

  const refreshHistory = useCallback(async (): Promise<HistoryEntry[]> => {
    setHistoryError("");
    try {
      const response = await fetch(`${API_URL}/history`, { cache: "no-store" });
      if (!response.ok) throw new Error(await readApiError(response, "Could not load video history."));
      const result = await response.json();
      const entries: HistoryEntry[] = Array.isArray(result.history) ? result.history : [];
      setHistory(entries);
      return entries;
    } catch (err) {
      setHistoryError(err instanceof Error ? err.message : "Could not load video history.");
      return [];
    } finally {
      setHistoryLoading(false);
    }
  }, []);

  useEffect(() => {
    void Promise.resolve().then(refreshHistory);
  }, [refreshHistory]);

  useEffect(() => {
    if (editingHistoryEntryId && draftProduct?.palette) return;
    let active = true;
    const query = new URLSearchParams({ style, tone });
    void fetch(`${API_URL}/style-palette?${query.toString()}`)
      .then(async (response) => {
        if (!response.ok) throw new Error(await readApiError(response, "Could not load the style palette."));
        return response.json();
      })
      .then((result) => {
        if (active && result.palette) setPalette(result.palette as Palette);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load the style palette.");
      });
    return () => { active = false; };
  }, [style, tone, editingHistoryEntryId, draftProduct?.palette]);

  useEffect(() => {
    if (!generationId || progressStatus !== "loading") return;
    let active = true;
    const pollProgress = async () => {
      try {
        const response = await fetch(`${API_URL}/generation-progress/${generationId}`, { cache: "no-store" });
        if (response.status === 404) return;
        if (!response.ok) throw new Error(await readApiError(response, "Could not refresh generation progress."));
        const result = await response.json();
        if (!active) return;
        setError((current) =>
          current.startsWith("Progress updates are temporarily unavailable") ? "" : current
        );
        setProgressPercent(Math.max(0, Math.min(100, Number(result.progress) || 0)));
        setProgressStage(result.stage || "Generating video");
        if (result.status === "completed") {
          setProgressPercent(100);
          setProgressStatus("completed");
        } else if (result.status === "failed") {
          setError(result.error || "Video generation failed.");
          setProgressStatus("idle");
        }
      } catch {
        if (active) setError("Progress updates are temporarily unavailable; generation is still running.");
      }
    };
    const timer = window.setInterval(() => { void pollProgress(); }, 750);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [generationId, progressStatus]);

  useEffect(() => () => {
    Object.values(imagePreviewUrls).forEach((url) => URL.revokeObjectURL(url));
  }, [imagePreviewUrls]);

  useEffect(() => {
    if (editingSceneIndex === null) return;
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setEditingSceneIndex(null);
        setSelectedFrameElement(null);
        setFrameGesture(null);
      }
    }
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [editingSceneIndex]);

  function startNewVideo() {
    setSelectedEntryId(null);
    setEditingHistoryEntryId(null);
    setPhase("create");
    setError("");
    setProgressStage("");
    setProgressPercent(0);
    setGenerationId(null);
    setProgressStatus("idle");
    setImages([]);
    setProductName("");
    setDescription("");
    setFeatures("");
    setTargetAudience("");
    setCallToAction("");
    setDuration(20);
    setStyle("Modern");
    setHeaderFontFamily("Arial");
    setHeaderTextSize(62);
    setContentFontFamily("Arial");
    setContentTextSize(28);
    setFormStep(1);
    setAspectRatio("16:9");
    setVideoResolution("1080p");
    setTone("Professional");
    setBackgroundMusic(true);
    setAudioSource("builtin");
    setAudioFile(null);
    setVoiceover(true);
    setRenamingId(null);
    setDraftProduct(null);
    setStoryboard(null);
    setEditingSceneIndex(null);
    setSelectedFrameElement(null);
    setFrameGesture(null);
    setManualNarration({});
    setImagePreviewUrls({});
  }

  function beginHistoryEdit(entry: HistoryEntry) {
    if (!entry.storyboard || entry.input_data.legacy) return;
    const savedProduct = entry.input_data;
    const product: ProductInput = {
      ...savedProduct,
      video_duration_seconds: savedProduct.video_duration_seconds ?? Math.round(entry.duration_seconds),
      image_files: savedProduct.image_files || [],
      image_urls: [],
    };
    setEditingHistoryEntryId(entry.id);
    setSelectedEntryId(null);
    setDraftProduct(product);
    setStoryboard(entry.storyboard);
    setStyle(product.video_style || "Modern");
    setTone(product.tone || "Professional");
    setDuration(product.video_duration_seconds || Math.round(entry.duration_seconds) || 20);
    setHeaderFontFamily(product.header_font_family || product.font_family || "Arial");
    setHeaderTextSize(product.header_text_size || product.text_size || 62);
    setContentFontFamily(product.content_font_family || product.font_family || "Arial");
    setContentTextSize(product.content_text_size || 28);
    setAspectRatio(
      isAspectRatio(product.aspect_ratio)
        ? product.aspect_ratio
        : isAspectRatio(entry.aspect_ratio)
          ? entry.aspect_ratio
          : "16:9",
    );
    setVideoResolution(isVideoResolution(product.video_resolution) ? product.video_resolution : "1080p");
    if (product.palette) setPalette(product.palette);
    setManualNarration({});
    setImagePreviewUrls({});
    setPhase("review");
    setError("");
    setProgressStage("");
    setProgressPercent(0);
    setProgressStatus("idle");
  }

  function narrationFromScene(scene: Scene) {
    return [scene.title, scene.caption, ...(scene.is_call_to_action ? [] : scene.points)]
      .map((part) => part.trim())
      .filter(Boolean)
      .join(". ");
  }

  function updateScene(index: number, patch: Partial<Scene>) {
    setStoryboard((current) => {
      if (!current) return current;
      const scenes = current.scenes.map((scene, sceneIndex) => {
        if (sceneIndex !== index) return scene;
        const updated = { ...scene, ...patch };
        if (
          !manualNarration[index] &&
          ("title" in patch || "caption" in patch || "points" in patch)
        ) {
          updated.narration = narrationFromScene(updated);
        }
        return updated;
      });
      return { ...current, scenes };
    });
  }

  function openFrameEditor(index: number) {
    if (!storyboard) return;
    const scene = storyboard.scenes[index];
    updateScene(index, {
      image_bounds: scene.image_filename
        ? scene.image_bounds || getDefaultBounds(scene.layout, "image")
        : null,
      text_bounds: scene.text_bounds || getDefaultBounds(scene.layout, "text"),
    });
    setEditingSceneIndex(index);
    setSelectedFrameElement(null);
    setCropMode(false);
  }

  function resetFramePositions() {
    if (editingSceneIndex === null || !storyboard) return;
    const scene = storyboard.scenes[editingSceneIndex];
    updateScene(editingSceneIndex, {
      image_bounds: scene.image_filename ? getDefaultBounds(scene.layout, "image") : null,
      text_bounds: getDefaultBounds(scene.layout, "text"),
      image_crop: null,
    });
    setSelectedFrameElement(null);
    setCropMode(false);
  }

  function startFrameGesture(
    event: ReactPointerEvent<HTMLElement>,
    sceneIndex: number,
    element: FrameElement,
    mode: FrameGestureMode,
  ) {
    event.preventDefault();
    event.stopPropagation();
    const canvas = frameCanvasRef.current;
    const scene = storyboard?.scenes[sceneIndex];
    if (!canvas || !scene) return;
    const rect = canvas.getBoundingClientRect();
    const bounds = element === "image"
      ? scene.image_bounds || getDefaultBounds(scene.layout, "image")
      : scene.text_bounds || getDefaultBounds(scene.layout, "text");
    setSelectedFrameElement(element);
    setFrameGesture({
      pointerId: event.pointerId,
      sceneIndex,
      element,
      mode,
      startX: event.clientX,
      startY: event.clientY,
      canvasWidth: rect.width,
      canvasHeight: rect.height,
      bounds,
      crop: scene.image_crop || DEFAULT_FRAME_CROP,
    });
  }

  function moveFrameGesture(event: ReactPointerEvent<HTMLDivElement>) {
    if (!frameGesture || event.pointerId !== frameGesture.pointerId) return;
    const deltaX = (event.clientX - frameGesture.startX) / frameGesture.canvasWidth;
    const deltaY = (event.clientY - frameGesture.startY) / frameGesture.canvasHeight;
    if (frameGesture.mode === "crop") {
      const sensitivity = Math.max(0.25, (frameGesture.crop.zoom - 1) / 2);
      updateScene(frameGesture.sceneIndex, {
        image_crop: {
          ...frameGesture.crop,
          x: Math.max(-1, Math.min(1, frameGesture.crop.x - deltaX / (frameGesture.bounds.width * sensitivity))),
          y: Math.max(-1, Math.min(1, frameGesture.crop.y - deltaY / (frameGesture.bounds.height * sensitivity))),
        },
      });
      return;
    }
    const minimumSize = 0.08;
    const start = frameGesture.bounds;
    const bounds = frameGesture.mode === "move"
      ? {
          ...start,
          x: Math.max(0, Math.min(1 - start.width, start.x + deltaX)),
          y: Math.max(0, Math.min(1 - start.height, start.y + deltaY)),
        }
      : {
          ...start,
          width: Math.max(minimumSize, Math.min(1 - start.x, start.width + deltaX)),
          height: Math.max(minimumSize, Math.min(1 - start.y, start.height + deltaY)),
        };
    updateScene(frameGesture.sceneIndex, {
      [frameGesture.element === "image" ? "image_bounds" : "text_bounds"]: bounds,
    });
  }

  function endFrameGesture(event: ReactPointerEvent<HTMLDivElement>) {
    if (frameGesture && event.pointerId === frameGesture.pointerId) setFrameGesture(null);
  }

  function closeFrameEditor() {
    setEditingSceneIndex(null);
    setSelectedFrameElement(null);
    setFrameGesture(null);
    setCropMode(false);
  }

  function syncNarration(index: number) {
    setManualNarration((current) => ({ ...current, [index]: false }));
    setStoryboard((current) => {
      if (!current) return current;
      return {
        ...current,
        scenes: current.scenes.map((scene, sceneIndex) =>
          sceneIndex === index ? { ...scene, narration: narrationFromScene(scene) } : scene
        ),
      };
    });
  }

  function continueToVideoSettings() {
    setError("");
    if (!productName.trim() || !description.trim()) {
      setError("Please enter the product name and description.");
      return;
    }
    if (images.length === 0) {
      setError("Please upload at least one product image.");
      return;
    }
    setFormStep(2);
  }

  function renderPaletteControls() {
    const paletteWarnings = getPaletteWarnings(palette);
    const fields: { key: keyof Palette; label: string }[] = [
      { key: "background", label: "Background" },
      { key: "accent", label: "Accent" },
      { key: "text", label: "Title text" },
      { key: "muted", label: "Caption text" },
    ];
    return (
      <div className="palette-editor">
        <div className="palette-preview" aria-label="Current video palette">
          {fields.map(({ key, label }) => (
            <span key={key} title={`${label}: ${palette[key]}`} style={{ backgroundColor: palette[key] }} />
          ))}
        </div>
        <div className="palette-controls">
          {fields.map(({ key, label }) => (
            <label key={key}>
              <span>{label}</span>
              <input
                type="color"
                aria-label={`${label} color`}
                value={palette[key]}
                onChange={(event) => setPalette((current) => ({ ...current, [key]: event.target.value }))}
              />
            </label>
          ))}
        </div>
        {paletteWarnings.length > 0 && (
          <div className="palette-warning" role="status" aria-live="polite">
            <strong>Palette warning</strong>
            <ul>{paletteWarnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>
            <p>You can keep these colors; this warning will not prevent video generation.</p>
          </div>
        )}
      </div>
    );
  }

  function renderProgressPanel(description: string) {
    const remaining = Math.max(0, 100 - progressPercent);
    return (
      <section className={`generation-status ${progressStatus}`}>
        <div>
          <strong>{progressStage}</strong>
          <span>{progressPercent}% complete · {remaining}% remaining</span>
        </div>
        <div
          className="generation-progress-track"
          role="progressbar"
          aria-label="Generation progress"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={progressPercent}
        >
          <div style={{ width: `${progressPercent}%` }} />
        </div>
        <p>{description}</p>
      </section>
    );
  }

  async function generateVideo() {
    setError("");
    setProgressStatus("idle");
    setProgressStage("");

    if (!productName.trim() || !description.trim()) {
      setError("Please enter the product name and description.");
      return;
    }
    if (images.length === 0) {
      setError("Please upload at least one product image.");
      return;
    }
    if (!Number.isFinite(duration) || duration < 5 || duration > 240) {
      setError("Video duration must be between 5 and 240 seconds.");
      return;
    }
    if (backgroundMusic && audioSource === "upload" && !audioFile) {
      setError("Choose an audio file or switch back to the built-in background track.");
      return;
    }

    setLoading(true);
    setProgressStatus("loading");
    const requestId = crypto.randomUUID();
    setGenerationId(requestId);
    setProgressPercent(2);
    try {
      setProgressStage("Uploading product images...");
      const formData = new FormData();
      images.forEach((image) => formData.append("files", image));
      const uploadResponse = await fetch(`${API_URL}/upload-images`, { method: "POST", body: formData });
      if (!uploadResponse.ok) throw new Error(await readApiError(uploadResponse, "Image upload failed."));
      const uploadResult = await uploadResponse.json();
      const uploadedImages: string[] = uploadResult.uploaded_images.map((image: { filename: string }) => image.filename);
      if (uploadedImages.length !== images.length) {
        throw new Error("The server did not confirm every uploaded image.");
      }
      setProgressPercent(10);
      const previews: Record<string, string> = {};
      uploadResult.uploaded_images.forEach((image: { filename: string }, index: number) => {
        const selectedFile = images[index];
        if (selectedFile) previews[image.filename] = URL.createObjectURL(selectedFile);
      });
      setImagePreviewUrls(previews);

      let backgroundMusicFilename: string | null = null;
      if (backgroundMusic && audioSource === "upload" && audioFile) {
        setProgressStage("Uploading background audio...");
        const audioForm = new FormData();
        audioForm.append("file", audioFile);
        const audioResponse = await fetch(`${API_URL}/upload-audio`, { method: "POST", body: audioForm });
        if (!audioResponse.ok) throw new Error(await readApiError(audioResponse, "Background audio upload failed."));
        const audioResult = await audioResponse.json();
        backgroundMusicFilename = audioResult.audio.filename;
        setProgressPercent(15);
      }

      setProgressStage("Preparing product information...");
      const productData: ProductInput = {
        product_name: productName.trim(),
        description: description.trim(),
        features: features.split("\n").map((feature) => feature.trim()).filter(Boolean),
        target_audience: targetAudience.trim() || null,
        video_duration_seconds: Number(duration),
        video_style: style,
        header_font_family: headerFontFamily,
        header_text_size: headerTextSize,
        content_font_family: contentFontFamily,
        content_text_size: contentTextSize,
        aspect_ratio: aspectRatio,
        video_resolution: videoResolution,
        tone,
        call_to_action: callToAction.trim(),
        image_files: uploadedImages,
        background_music: backgroundMusic,
        background_music_filename: backgroundMusicFilename,
        voiceover,
      };

      setProgressStage("Generating storyboard for your review...");
      setProgressPercent(20);
      const storyboardResponse = await fetch(`${API_URL}/generate-storyboard`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Generation-ID": requestId },
        body: JSON.stringify(productData),
      });
      if (!storyboardResponse.ok) throw new Error(await readApiError(storyboardResponse, "Storyboard generation failed."));
      const storyboardResult = await storyboardResponse.json();
      setDraftProduct(productData);
      setStoryboard(storyboardResult.storyboard as Storyboard);
      setManualNarration({});
      setPhase("review");
      setProgressPercent(100);
      setProgressStatus("idle");
      setProgressStage("");
      setGenerationId(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
      setProgressStatus("idle");
      setProgressStage("");
      setGenerationId(null);
    } finally {
      setLoading(false);
    }
  }

  async function approveStoryboard() {
    if (!draftProduct || !storyboard) return;
    const editedEntryId = editingHistoryEntryId;
    setError("");
    setLoading(true);
    setProgressStatus("loading");
    const requestId = crypto.randomUUID();
    setGenerationId(requestId);
    setProgressPercent(2);
    setProgressStage(editedEntryId ? "Rendering your revised video..." : "Rendering your approved storyboard...");
    try {
      const endpoint = editedEntryId
        ? `/history/${encodeURIComponent(editedEntryId)}/edit`
        : "/generate-approved-video";
      const requestBody = { product: draftProduct, storyboard, palette };
      const response = await fetch(`${API_URL}${endpoint}`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Generation-ID": requestId },
        body: JSON.stringify(requestBody),
      });
      if (!response.ok) throw new Error(await readApiError(response, "Video generation failed."));
      const result = await response.json();
      const entries = await refreshHistory();
      const savedEntry = entries.find((entry) => entry.id === String(result.history_id));
      setProgressStage("Video generated successfully and saved to History.");
      setProgressPercent(100);
      setProgressStatus("completed");
      if (savedEntry) {
        setSelectedEntryId(savedEntry.id);
        setEditingHistoryEntryId(null);
        setDraftProduct(null);
        setStoryboard(null);
        setPhase("create");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Video generation failed.");
      setProgressStatus("idle");
      setProgressStage("");
      setGenerationId(null);
    } finally {
      setLoading(false);
    }
  }

  function beginRename(entry: HistoryEntry) {
    setRenamingId(entry.id);
    setRenameValue(entry.display_name);
    setRenameError("");
  }

  async function saveRename(entryId: string) {
    const cleaned = renameValue.trim();
    if (!cleaned) {
      setRenameError("Please enter a name for this video.");
      return;
    }
    try {
      const response = await fetch(`${API_URL}/history/${entryId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ display_name: cleaned }),
      });
      if (!response.ok) throw new Error(await readApiError(response, "Could not rename this video."));
      const result = await response.json();
      const updatedEntry = result.history;
      setHistory((current) => current.map((entry) => entry.id === entryId ? updatedEntry : entry));
      setRenamingId(null);
      setRenameError("");
    } catch (err) {
      setRenameError(err instanceof Error ? err.message : "Could not rename this video.");
    }
  }

  function formatDate(value: string) {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
  }

  function renderInputDetails(entry: HistoryEntry) {
    if (entry.input_data?.legacy) {
      return (
        <p className="sidebar-legacy-note">
          This video was created before History was added. Its MP4 was imported, but the original inputs and settings were not saved.
        </p>
      );
    }

    const input = entry.input_data || {};
    return (
      <div className="saved-inputs">
        <div className="saved-input-grid">
          <div><span>Product</span><strong>{input.product_name || entry.product_name || "Not available"}</strong></div>
          <div><span>Style</span><strong>{input.video_style || "Not recorded"}</strong></div>
          <div><span>Header typography</span><strong>{input.header_font_family || input.font_family || "Arial"} · {input.header_text_size || input.text_size || 62}px</strong></div>
          <div><span>Content typography</span><strong>{input.content_font_family || input.font_family || "Arial"} · {input.content_text_size || (input.text_size ? Math.max(16, Math.min(64, Math.round(input.text_size * 28 / 62))) : 28)}px</strong></div>
          <div><span>Tone</span><strong>{input.tone || "Not recorded"}</strong></div>
          <div><span>Duration</span><strong>{input.video_duration_seconds ? `${input.video_duration_seconds} seconds` : "Not recorded"}</strong></div>
          <div><span>Aspect ratio</span><strong>{input.aspect_ratio || entry.aspect_ratio || "Not recorded"}</strong></div>
          <div><span>Resolution</span><strong>{input.video_resolution || "Not recorded"}</strong></div>
          <div><span>Voiceover</span><strong>{input.voiceover === undefined ? "Not recorded" : input.voiceover ? "Enabled" : "Disabled"}</strong></div>
          <div><span>Background music</span><strong>{input.background_music === undefined ? "Not recorded" : input.background_music ? "Enabled" : "Disabled"}</strong></div>
          <div><span>Target audience</span><strong>{input.target_audience || "Not specified"}</strong></div>
        </div>
        <div className="saved-input-long"><span>Description</span><p>{input.description || "Not recorded"}</p></div>
        <div className="saved-input-long"><span>Features</span><p>{input.features?.length ? input.features.join(" · ") : "None specified"}</p></div>
        <div className="saved-input-long"><span>Call to action</span><p>{input.call_to_action || "Not specified"}</p></div>
        <div className="saved-input-long"><span>Image files</span><p>{input.image_files?.join(", ") || "No image filenames recorded"}</p></div>
        {input.background_music_filename && (
          <div className="saved-input-long"><span>Custom background audio</span><p>{input.background_music_filename}</p></div>
        )}
        {input.palette && (
          <div className="saved-input-long">
            <span>Video palette</span>
            <div className="saved-palette-swatches">
              {Object.entries(input.palette).map(([name, color]) => (
                <span key={name} title={`${name}: ${color}`} style={{ backgroundColor: color }} />
              ))}
            </div>
          </div>
        )}
      </div>
    );
  }

  return (
    <main className="studio-shell">
      <aside className="studio-sidebar">
        <div className="sidebar-brand">
          <div className="brand-mark">V</div>
          <div><strong>Video Studio</strong><span>AI Product Creator</span></div>
        </div>

        <button className="new-video-button" onClick={startNewVideo}>
          <span className="new-video-plus">＋</span>
          New video
        </button>

        <div className="sidebar-section-heading">
          <span>Your videos</span>
          <button className="sidebar-refresh" onClick={() => void refreshHistory()} disabled={historyLoading} title="Refresh history" aria-label="Refresh history">↻</button>
        </div>

        <div className="sidebar-history-list">
          {historyLoading && <p className="sidebar-hint">Loading history…</p>}
          {!historyLoading && historyError && <p className="sidebar-error">{historyError}</p>}
          {!historyLoading && !historyError && history.length === 0 && (
            <p className="sidebar-hint">Your generated videos will appear here.</p>
          )}

          {history.map((entry) => (
            <div className={`sidebar-history-item ${selectedEntryId === entry.id ? "active" : ""}`} key={entry.id}>
              {renamingId === entry.id ? (
                <div className="sidebar-rename">
                  <input
                    aria-label="Rename video"
                    value={renameValue}
                    maxLength={120}
                    autoFocus
                    onChange={(event) => setRenameValue(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter") void saveRename(entry.id);
                      if (event.key === "Escape") { setRenamingId(null); setRenameError(""); }
                    }}
                  />
                  <div>
                    <button onClick={() => void saveRename(entry.id)}>Save</button>
                    <button onClick={() => { setRenamingId(null); setRenameError(""); }}>Cancel</button>
                  </div>
                  {renameError && <small>{renameError}</small>}
                </div>
              ) : (
                <>
                  <button className="history-select-button" onClick={() => {
                    setSelectedEntryId(entry.id);
                    setEditingHistoryEntryId(null);
                    setDraftProduct(null);
                    setStoryboard(null);
                    setPhase("create");
                    setProgressStatus("idle");
                    setProgressStage("");
                  }}>
                    <span className="history-item-icon">▹</span>
                    <span className="history-item-text">
                      <strong>{entry.display_name || entry.product_name || "Untitled video"}</strong>
                      <small>{new Date(entry.created_at).toLocaleDateString()}</small>
                    </span>
                  </button>
                  <button className="history-rename-button" title="Rename video" aria-label={`Rename ${entry.display_name}`} onClick={() => beginRename(entry)}>•••</button>
                </>
              )}
            </div>
          ))}
        </div>

        <div className="sidebar-footer">
          <span className="sidebar-footer-dot" />
          <span>Videos are saved in your local history</span>
        </div>
      </aside>

      <section className="studio-main">
        <header className="studio-topbar">
          <div>
            <span className="topbar-eyebrow">PRODUCT VIDEO GENERATOR</span>
            <h1>{selectedEntry ? selectedEntry.display_name : "Create a promotional video"}</h1>
          </div>
          {selectedEntry && (
            <button className="topbar-new-button" onClick={startNewVideo}>＋ New video</button>
          )}
        </header>

        {progressStatus !== "idle" && renderProgressPanel(
          progressStatus === "completed"
            ? "Video generated successfully and saved to History."
            : phase === "review"
              ? "Keep this page open while your approved video is rendered."
              : "Progress updates follow the current generation stage."
        )}

        {selectedEntry ? (
          <div className="detail-view">
            <div className="detail-video-panel">
              <div className="detail-video-heading">
                <div>
                  <h2>{selectedEntry.display_name}</h2>
                  <p>{selectedEntry.product_name} · {formatDate(selectedEntry.created_at)}</p>
                </div>
                <div className="detail-video-actions">
                  {selectedEntry.storyboard && !selectedEntry.input_data.legacy && (
                    <button className="detail-edit-button" onClick={() => beginHistoryEdit(selectedEntry)}>
                      Edit frames
                    </button>
                  )}
                  <a className="detail-download-button" href={getVideoUrl(selectedEntry.video_url)} download={selectedEntry.video_filename}>↓ Download</a>
                </div>
              </div>
              <video
                key={selectedEntry.id}
                src={getVideoUrl(selectedEntry.video_url)}
                controls
                preload="metadata"
                className="detail-video-player"
              />
              <div className="detail-meta-row">
                <span>{selectedEntry.duration_seconds > 0 ? `${selectedEntry.duration_seconds}s` : "Duration unavailable"}</span>
                <span>{selectedEntry.aspect_ratio || "Aspect ratio unavailable"}</span>
                <span>{selectedEntry.input_data.video_resolution || "Resolution unavailable"}</span>
                <span>{selectedEntry.product_name}</span>
              </div>
            </div>

            <section className="saved-input-panel">
              <div className="saved-input-heading">
                <div><h2>Generation details</h2><p>The original information and settings used to create this video.</p></div>
                <button className="detail-rename-button" onClick={() => beginRename(selectedEntry)}>Rename video</button>
              </div>
              {selectedEntry.storyboard && !selectedEntry.input_data.legacy && (
                <p className="edit-copy-note">Edits create a new history entry; this original video will remain unchanged.</p>
              )}
              {renderInputDetails(selectedEntry)}
            </section>
          </div>
        ) : phase === "review" && storyboard && draftProduct ? (
          <div className="create-view storyboard-review">
            <div className="create-intro">
              <div className="create-icon">✎</div>
              <h2>{editingHistoryEntryId ? "Edit the rendered video" : "Review your storyboard"}</h2>
              <p>{editingHistoryEntryId
                ? "Make frame changes and render a revised copy. Saved images and storyboard are reused; the MP4 must be encoded again because its scenes and transitions are combined. Your existing video will remain in History."
                : "Click a frame to enlarge it, then double-click text to edit it in place. Choose an image or update narration below."}</p>
            </div>

            <section className="form-panel review-palette-panel">
              <div className="form-panel-heading"><span>✦</span><h2>Video color palette</h2></div>
              <p className="form-help">Suggested from {draftProduct.video_style} style and {draftProduct.tone} tone. Your choices apply to every scene.</p>
              {renderPaletteControls()}
            </section>

            <section className="form-panel review-typography-panel">
              <div className="form-panel-heading"><span>Aa</span><h2>Typography</h2></div>
              <label className="scene-field-label" htmlFor="review-video-resolution">Video resolution</label>
              <select
                id="review-video-resolution"
                value={isVideoResolution(draftProduct.video_resolution) ? draftProduct.video_resolution : "1080p"}
                onChange={(event) => {
                  const selectedResolution = event.target.value;
                  if (isVideoResolution(selectedResolution)) {
                    setVideoResolution(selectedResolution);
                    setDraftProduct((current) => current ? { ...current, video_resolution: selectedResolution } : current);
                  }
                }}
              >
                <option value="480p">480p</option>
                <option value="720p">720p</option>
                <option value="1080p">1080p (Full HD)</option>
                <option value="1440p">1440p (QHD)</option>
                <option value="2160p">2160p (4K)</option>
              </select>
              <label className="scene-field-label" htmlFor="review-header-font">Header font family</label>
              <select
                id="review-header-font"
                value={draftProduct.header_font_family || draftProduct.font_family || headerFontFamily}
                onChange={(event) => {
                  const selectedFamily = event.target.value as FontFamily;
                  setHeaderFontFamily(selectedFamily);
                  setDraftProduct((current) => current ? { ...current, header_font_family: selectedFamily } : current);
                }}
              >
                {FONT_FAMILIES.map((family) => <option key={family} value={family}>{family}</option>)}
              </select>
              <label className="scene-field-label" htmlFor="review-header-size">Header text size: {draftProduct.header_text_size || headerTextSize}px</label>
              <input
                id="review-header-size"
                type="range"
                min="32"
                max="96"
                step="2"
                value={draftProduct.header_text_size || headerTextSize}
                onChange={(event) => {
                  const selectedSize = Number(event.target.value);
                  setHeaderTextSize(selectedSize);
                  setDraftProduct((current) => current ? { ...current, header_text_size: selectedSize } : current);
                }}
              />
              <label className="scene-field-label" htmlFor="review-content-font">Content font family</label>
              <select
                id="review-content-font"
                value={draftProduct.content_font_family || draftProduct.font_family || contentFontFamily}
                onChange={(event) => {
                  const selectedFamily = event.target.value as FontFamily;
                  setContentFontFamily(selectedFamily);
                  setDraftProduct((current) => current ? { ...current, content_font_family: selectedFamily } : current);
                }}
              >
                {FONT_FAMILIES.map((family) => <option key={family} value={family}>{family}</option>)}
              </select>
              <label className="scene-field-label" htmlFor="review-content-size">Content text size: {draftProduct.content_text_size || contentTextSize}px</label>
              <input
                id="review-content-size"
                type="range"
                min="16"
                max="64"
                step="1"
                value={draftProduct.content_text_size || contentTextSize}
                onChange={(event) => {
                  const selectedSize = Number(event.target.value);
                  setContentTextSize(selectedSize);
                  setDraftProduct((current) => current ? { ...current, content_text_size: selectedSize } : current);
                }}
              />
              <p className="form-help">Header and content typography are applied throughout the video.</p>
            </section>

            <section className="review-image-library">
              <strong>Uploaded images</strong>
              <div>
                {(draftProduct.image_files || []).map((filename, index) => (
                  <figure key={filename}>
                    <Image src={imagePreviewUrls[filename] || getImageUrl(filename)} alt={`Uploaded image ${index + 1}`} width={192} height={136} unoptimized />
                    <figcaption>Image {index + 1}</figcaption>
                  </figure>
                ))}
              </div>
            </section>

            <div className="scene-review-list">
              {storyboard.scenes.map((scene, index) => {
                const imageUrl = scene.image_filename
                  ? imagePreviewUrls[scene.image_filename] || getImageUrl(scene.image_filename)
                  : "";
                const aspectRatio = isAspectRatio(draftProduct.aspect_ratio)
                  ? draftProduct.aspect_ratio
                  : "16:9";
                const previewHeaderFont = draftProduct.header_font_family || draftProduct.font_family || headerFontFamily;
                const previewHeaderSize = draftProduct.header_text_size || draftProduct.text_size || headerTextSize;
                const previewContentFont = draftProduct.content_font_family || draftProduct.font_family || contentFontFamily;
                const previewContentSize = draftProduct.content_text_size || contentTextSize;
                return (
                  <article className="scene-edit-card" key={`scene-${index}`}>
                    <div className="scene-edit-heading">
                      <div><span>SCENE {index + 1}</span><strong>{scene.duration_seconds.toFixed(1)} seconds</strong></div>
                      {scene.is_call_to_action && <small>Final call to action</small>}
                    </div>
                    <button
                      type="button"
                      className="scene-preview-trigger"
                      aria-label={`Open frame editor for scene ${index + 1}`}
                      onClick={() => openFrameEditor(index)}
                    >
                      <FrameCanvas
                        scene={scene}
                        imageUrl={imageUrl}
                        aspectRatio={aspectRatio}
                        palette={palette}
                        headerFontFamily={previewHeaderFont}
                        headerTextSize={previewHeaderSize}
                        contentFontFamily={previewContentFont}
                        contentTextSize={previewContentSize}
                      />
                    </button>

                    <label className="scene-field-label">Scene image</label>
                    <select
                      value={scene.image_filename || ""}
                      onChange={(event) => {
                        const selectedImage = event.target.value || null;
                        updateScene(index, {
                          image_filename: selectedImage,
                          image_bounds: selectedImage ? getDefaultBounds(scene.layout, "image") : null,
                          image_crop: null,
                        });
                      }}
                    >
                      <option value="">No image (designed slide)</option>
                      {(draftProduct.image_files || []).map((filename, imageIndex) => (
                        <option key={filename} value={filename}>Image {imageIndex + 1}</option>
                      ))}
                    </select>

                    <label className="scene-field-label">Voiceover narration</label>
                    <textarea
                      rows={3}
                      value={scene.narration}
                      onChange={(event) => {
                        setManualNarration((current) => ({ ...current, [index]: true }));
                        updateScene(index, { narration: event.target.value });
                      }}
                    />
                  </article>
                );
              })}
            </div>

            {editingSceneIndex !== null && (() => {
              const scene = storyboard.scenes[editingSceneIndex];
              if (!scene) return null;
              const editorAspectRatio = isAspectRatio(draftProduct.aspect_ratio)
                ? draftProduct.aspect_ratio
                : "16:9";
              const imageUrl = scene.image_filename
                ? imagePreviewUrls[scene.image_filename] || getImageUrl(scene.image_filename)
                : "";
              return (
                <div
                  className="frame-editor-backdrop"
                  onMouseDown={(event) => {
                    if (event.target === event.currentTarget) closeFrameEditor();
                  }}
                >
                  <section
                    className="frame-editor-dialog"
                    role="dialog"
                    aria-modal="true"
                    aria-labelledby="frame-editor-title"
                  >
                    <header className="frame-editor-heading">
                      <div>
                        <h2 id="frame-editor-title">Edit scene {editingSceneIndex + 1}</h2>
                        <p>Drag or resize the image and text box. Double-click text to edit it, then click away to save. Crop image lets you zoom and reposition the crop.</p>
                      </div>
                      <button type="button" className="frame-editor-close" onClick={closeFrameEditor} aria-label="Close frame editor">×</button>
                    </header>
                    <div className="frame-editor-controls">
                      <div>
                        <label className="scene-field-label" htmlFor="frame-editor-layout">Image and text layout</label>
                        <select
                          id="frame-editor-layout"
                          value={scene.image_filename ? scene.layout : "full_screen_overlay"}
                          disabled={!scene.image_filename}
                          onChange={(event) => {
                            const selectedLayout = event.target.value as SceneLayout;
                            updateScene(editingSceneIndex, {
                              layout: selectedLayout,
                              image_bounds: scene.image_filename ? getDefaultBounds(selectedLayout, "image") : null,
                              text_bounds: getDefaultBounds(selectedLayout, "text"),
                              image_crop: null,
                            });
                          }}
                        >
                          {!LAYOUT_OPTIONS_BY_ASPECT_RATIO[editorAspectRatio].some((option) => option.value === scene.layout) && scene.image_filename && (
                            <option value={scene.layout}>Existing layout ({scene.layout})</option>
                          )}
                          {LAYOUT_OPTIONS_BY_ASPECT_RATIO[editorAspectRatio].map((option) => (
                            <option key={option.value} value={option.value}>{option.label}</option>
                          ))}
                        </select>
                      </div>
                      <button className="scene-sync-button" type="button" onClick={() => syncNarration(editingSceneIndex)}>
                        Use visible text as narration
                      </button>
                      <div className="frame-crop-controls">
                        <button
                          className="scene-sync-button"
                          type="button"
                          disabled={!scene.image_filename}
                          onClick={() => {
                            if (cropMode) {
                              setCropMode(false);
                              setSelectedFrameElement(null);
                              setFrameGesture(null);
                              return;
                            }
                            updateScene(editingSceneIndex, {
                              image_crop: scene.image_crop || DEFAULT_FRAME_CROP,
                            });
                            setCropMode(true);
                            setSelectedFrameElement("image");
                          }}
                        >
                          {cropMode ? "Finish crop" : "Crop image"}
                        </button>
                        {cropMode && (
                          <label className="frame-crop-zoom">
                            <span>Zoom: {Math.round((scene.image_crop?.zoom || 1) * 100)}%</span>
                            <input
                              type="range"
                              min="1"
                              max="4"
                              step="0.05"
                              value={scene.image_crop?.zoom || 1}
                              onChange={(event) => {
                                const crop = scene.image_crop || DEFAULT_FRAME_CROP;
                                updateScene(editingSceneIndex, {
                                  image_crop: { ...crop, zoom: Number(event.target.value) },
                                });
                              }}
                            />
                          </label>
                        )}
                        {scene.image_crop && !cropMode && (
                          <button
                            className="scene-sync-button"
                            type="button"
                            onClick={() => {
                              updateScene(editingSceneIndex, { image_crop: null });
                              setSelectedFrameElement(null);
                            }}
                          >
                            Reset crop
                          </button>
                        )}
                      </div>
                    </div>
                    <div className="frame-editor-stage">
                      <FrameCanvas
                        scene={scene}
                        imageUrl={imageUrl}
                        aspectRatio={editorAspectRatio}
                        palette={palette}
                        headerFontFamily={draftProduct.header_font_family || draftProduct.font_family || headerFontFamily}
                        headerTextSize={draftProduct.header_text_size || draftProduct.text_size || headerTextSize}
                        contentFontFamily={draftProduct.content_font_family || draftProduct.font_family || contentFontFamily}
                        contentTextSize={draftProduct.content_text_size || contentTextSize}
                        large
                        interactive
                        cropMode={cropMode}
                        selectedElement={selectedFrameElement}
                        canvasRef={frameCanvasRef}
                        onElementPointerDown={(event, element, mode) => (
                          startFrameGesture(event, editingSceneIndex, element, mode)
                        )}
                        onCanvasPointerMove={moveFrameGesture}
                        onCanvasPointerUp={endFrameGesture}
                        onTextChange={(field, value, pointIndex) => {
                          if (field === "points" && pointIndex !== undefined) {
                            updateScene(editingSceneIndex, {
                              points: scene.points.map((point, index) => index === pointIndex ? value : point),
                            });
                          } else if (field === "title") {
                            updateScene(editingSceneIndex, { title: value });
                          } else if (field === "caption") {
                            updateScene(editingSceneIndex, { caption: value });
                          }
                        }}
                      />
                    </div>
                    <footer className="frame-editor-actions">
                      <button type="button" className="topbar-new-button" onClick={resetFramePositions}>Reset to layout</button>
                      <button type="button" className="generate-video-button" onClick={closeFrameEditor}>Done</button>
                    </footer>
                  </section>
                </div>
              );
            })()}

            {error && <div className="studio-error">{error}</div>}

            <div className="review-actions">
              <button
                className="topbar-new-button"
                onClick={() => {
                  if (editingHistoryEntryId) {
                    setSelectedEntryId(editingHistoryEntryId);
                    setEditingHistoryEntryId(null);
                    setDraftProduct(null);
                    setStoryboard(null);
                    setPhase("create");
                  } else {
                    setPhase("create");
                  }
                  setError("");
                }}
                disabled={loading}
              >
                {editingHistoryEntryId ? "Back to video" : "Back to settings"}
              </button>
              <button className="generate-video-button" onClick={() => void approveStoryboard()} disabled={loading}>
                {loading
                  ? <><span className="button-spinner" /> Rendering video ({progressPercent}%)…</>
                  : editingHistoryEntryId ? "Render revised video" : <>Approve &amp; generate video</>}
              </button>
            </div>
          </div>
        ) : (
          <div className={`create-view creation-wizard step-${formStep}`}>
            <div className="wizard-stepper" aria-label="Video creation steps">
              <div className={`wizard-step ${formStep === 1 ? "active" : "complete"}`} aria-current={formStep === 1 ? "step" : undefined}>
                <span>1</span><div><strong>Product info</strong><small>Details and images</small></div>
              </div>
              <div className={`wizard-step-line ${formStep === 2 ? "complete" : ""}`} />
              <div className={`wizard-step ${formStep === 2 ? "active" : ""}`} aria-current={formStep === 2 ? "step" : undefined}>
                <span>2</span><div><strong>Video settings</strong><small>Style and sound</small></div>
              </div>
            </div>

            <div className="create-intro">
              <h2>{formStep === 1 ? "Tell us about your product" : "Set up your video"}</h2>
              <p>{formStep === 1
                ? "Add the product details and images that should appear in your video."
                : "Choose the look, typography, colours, and audio for your video."}</p>
            </div>

            {formStep === 1 ? (
              <section className="form-panel wizard-panel">
                <div className="form-panel-heading"><span>01</span><h2>Product information</h2></div>
                <label>Product name <b>*</b></label>
                <input value={productName} onChange={(event) => setProductName(event.target.value)} placeholder="e.g. Wireless Headphones" />

                <label>Description <b>*</b></label>
                <textarea value={description} onChange={(event) => setDescription(event.target.value)} placeholder="Describe your product and what makes it useful..." rows={4} />

                <label>Product features</label>
                <textarea value={features} onChange={(event) => setFeatures(event.target.value)} placeholder={"Enter one feature per line:\nNoise cancellation\nLong battery life\nBluetooth connectivity"} rows={4} />

                <label>Target audience</label>
                <input value={targetAudience} onChange={(event) => setTargetAudience(event.target.value)} placeholder="e.g. Music lovers and professionals" />

                <label>Call to action</label>
                <input value={callToAction} onChange={(event) => setCallToAction(event.target.value)} placeholder="e.g. Shop Now!" />

                <label htmlFor="video-duration">Video duration (seconds)</label>
                <input id="video-duration" type="number" min="5" max="240" value={duration} onChange={(event) => setDuration(Number(event.target.value))} />
                <p className="form-help">Choose a duration from 5 seconds up to 4 minutes.</p>

                <label>Product images <b>*</b></label>
                <input type="file" accept="image/png,image/jpeg,image/webp" multiple onChange={(event) => setImages(Array.from(event.target.files || []))} />
                {images.length > 0 && <p className="selected-images">{images.length} image(s) selected</p>}
                <p className="image-guidance">Recommended: around {recommendedImageCount} images for a {duration}-second video. You can upload fewer or more.</p>
              </section>
            ) : (
              <section className="form-panel wizard-panel">
                <div className="form-panel-heading"><span>02</span><h2>Video settings</h2></div>
                <label htmlFor="video-style">Video style</label>
                <select id="video-style" value={style} onChange={(event) => setStyle(event.target.value)}>
                  <option>Modern</option><option>Cinematic</option><option>Minimal</option><option>Luxury</option><option>Energetic</option><option>Playful</option><option>Tech</option><option>Corporate</option><option>Bold</option><option>Documentary</option>
                </select>
                <p className="form-help">Sets the visual direction and composition.</p>

                <label htmlFor="header-font-family">Header font family</label>
                <select id="header-font-family" value={headerFontFamily} onChange={(event) => setHeaderFontFamily(event.target.value as FontFamily)}>
                  {FONT_FAMILIES.map((family) => <option key={family} value={family}>{family}</option>)}
                </select>

                <label htmlFor="header-text-size">Header text size: {headerTextSize}px</label>
                <input id="header-text-size" type="range" min="32" max="96" step="2" value={headerTextSize} onChange={(event) => setHeaderTextSize(Number(event.target.value))} />

                <label htmlFor="content-font-family">Content font family</label>
                <select id="content-font-family" value={contentFontFamily} onChange={(event) => setContentFontFamily(event.target.value as FontFamily)}>
                  {FONT_FAMILIES.map((family) => <option key={family} value={family}>{family}</option>)}
                </select>

                <label htmlFor="content-text-size">Content text size: {contentTextSize}px</label>
                <input id="content-text-size" type="range" min="16" max="64" step="1" value={contentTextSize} onChange={(event) => setContentTextSize(Number(event.target.value))} />
                <p className="form-help">Header and content typography are scaled for the selected video resolution.</p>

                <label htmlFor="aspect-ratio">Aspect ratio</label>
                <select id="aspect-ratio" value={aspectRatio} onChange={(event) => {
                  if (isAspectRatio(event.target.value)) setAspectRatio(event.target.value);
                }}>
                  <option>16:9</option><option>9:16</option><option>1:1</option>
                </select>

                <label htmlFor="video-resolution">Video resolution</label>
                <select id="video-resolution" value={videoResolution} onChange={(event) => {
                  if (isVideoResolution(event.target.value)) setVideoResolution(event.target.value);
                }}>
                  <option value="480p">480p</option>
                  <option value="720p">720p</option>
                  <option value="1080p">1080p (Full HD)</option>
                  <option value="1440p">1440p (QHD)</option>
                  <option value="2160p">2160p (4K)</option>
                </select>
                <p className="form-help">Higher resolutions create larger files and take longer to render.</p>

                <label htmlFor="video-tone">Tone</label>
                <select id="video-tone" value={tone} onChange={(event) => setTone(event.target.value)}>
                  <option>Professional</option><option>Friendly</option><option>Persuasive</option><option>Exciting</option><option>Informative</option>
                </select>
                <p className="form-help">Influences wording and narration delivery.</p>

                <label>Color palette</label>
                <p className="form-help">Suggested from your video style and tone; applied throughout the video.</p>
                {renderPaletteControls()}

                <div className="form-toggle-row">
                  <label htmlFor="music">Background music</label>
                  <input id="music" type="checkbox" checked={backgroundMusic} onChange={(event) => setBackgroundMusic(event.target.checked)} />
                </div>
                {backgroundMusic && (
                  <>
                    <label htmlFor="audio-source">Background audio track</label>
                    <select id="audio-source" value={audioSource} onChange={(event) => setAudioSource(event.target.value as "builtin" | "upload")}>
                      <option value="builtin">Use built-in track</option>
                      <option value="upload">Upload my own audio</option>
                    </select>
                    {audioSource === "upload" && (
                      <>
                        <input
                          type="file"
                          accept=".mp3,.wav,.m4a,.aac,.ogg,audio/*"
                          aria-label="Upload background audio"
                          onChange={(event) => setAudioFile(event.target.files?.[0] || null)}
                        />
                        {audioFile && <p className="selected-images">Selected audio: {audioFile.name}</p>}
                      </>
                    )}
                  </>
                )}
                <div className="form-toggle-row">
                  <label htmlFor="voiceover">Voiceover</label>
                  <input id="voiceover" type="checkbox" checked={voiceover} onChange={(event) => setVoiceover(event.target.checked)} />
                </div>
              </section>
            )}

            {error && <div className="studio-error">{error}</div>}

            <div className="wizard-actions">
              {formStep === 2 && (
                <button className="topbar-new-button" onClick={() => { setError(""); setFormStep(1); }} disabled={loading}>
                  Back to product info
                </button>
              )}
              {formStep === 1 ? (
                <button className="generate-video-button" onClick={continueToVideoSettings}>
                  Next: video settings <span aria-hidden="true">→</span>
                </button>
              ) : (
                <button className="generate-video-button" onClick={generateVideo} disabled={loading}>
                  {loading ? <><span className="button-spinner" /> Generating storyboard ({progressPercent}%)…</> : <>✦ Generate storyboard</>}
                </button>
              )}
            </div>
            {loading && formStep === 2 && <p className="wizard-loading-note">Keep this page open while your storyboard is being created.</p>}
          </div>
        )}
      </section>
    </main>
  );
}
