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
import BatchWorkspace from "./batch-workspace";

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
type FrameCrop = { x: number; y: number; width: number; height: number };
type FrameElement = "image" | "text";
type FrameGestureMode = "move" | "resize" | "crop";
type CropHandle = "move" | "n" | "ne" | "e" | "se" | "s" | "sw" | "w" | "nw";
const DEFAULT_FRAME_CROP: FrameCrop = { x: 0, y: 0, width: 1, height: 1 };
const CROP_HANDLES: { handle: CropHandle; label: string }[] = [
  { handle: "nw", label: "top-left" },
  { handle: "n", label: "top edge" },
  { handle: "ne", label: "top-right" },
  { handle: "e", label: "right edge" },
  { handle: "se", label: "bottom-right" },
  { handle: "s", label: "bottom edge" },
  { handle: "sw", label: "bottom-left" },
  { handle: "w", label: "left edge" },
];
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
function fitBoundsToImageAspect(
  bounds: FrameBounds,
  frameAspectRatio: AspectRatio,
  imageAspectRatio: number,
): FrameBounds {
  if (
    !Number.isFinite(imageAspectRatio) ||
    imageAspectRatio <= 0 ||
    bounds.width <= 0 ||
    bounds.height <= 0
  ) return bounds;
  const frameAspect = PREVIEW_SIZE_BY_ASPECT_RATIO[frameAspectRatio].width /
    PREVIEW_SIZE_BY_ASPECT_RATIO[frameAspectRatio].height;
  let width = bounds.width;
  let height = bounds.height;
  if ((width / height) * frameAspect > imageAspectRatio) {
    width = (height * imageAspectRatio) / frameAspect;
  } else {
    height = (width * frameAspect) / imageAspectRatio;
  }
  return {
    x: bounds.x + (bounds.width - width) / 2,
    y: bounds.y + (bounds.height - height) / 2,
    width,
    height,
  };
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

function adjustCrop(crop: FrameCrop, handle: CropHandle, deltaX: number, deltaY: number): FrameCrop {
  const minimumSize = 0.05;
  if (handle === "move") {
    return {
      ...crop,
      x: Math.max(0, Math.min(1 - crop.width, crop.x + deltaX)),
      y: Math.max(0, Math.min(1 - crop.height, crop.y + deltaY)),
    };
  }

  const right = crop.x + crop.width;
  const bottom = crop.y + crop.height;
  const clamp = (value: number, minimum: number, maximum: number) =>
    Math.max(minimum, Math.min(maximum, value));

  switch (handle) {
    case "nw":
      return {
        x: clamp(crop.x + deltaX, 0, right - minimumSize),
        y: clamp(crop.y + deltaY, 0, bottom - minimumSize),
        width: right - clamp(crop.x + deltaX, 0, right - minimumSize),
        height: bottom - clamp(crop.y + deltaY, 0, bottom - minimumSize),
      };
    case "ne":
      return {
        x: crop.x,
        y: clamp(crop.y + deltaY, 0, bottom - minimumSize),
        width: clamp(right + deltaX, crop.x + minimumSize, 1) - crop.x,
        height: bottom - clamp(crop.y + deltaY, 0, bottom - minimumSize),
      };
    case "se":
      return {
        x: crop.x,
        y: crop.y,
        width: clamp(right + deltaX, crop.x + minimumSize, 1) - crop.x,
        height: clamp(bottom + deltaY, crop.y + minimumSize, 1) - crop.y,
      };
    case "sw":
      return {
        x: clamp(crop.x + deltaX, 0, right - minimumSize),
        y: crop.y,
        width: right - clamp(crop.x + deltaX, 0, right - minimumSize),
        height: clamp(bottom + deltaY, crop.y + minimumSize, 1) - crop.y,
      };
    case "n":
      return {
        ...crop,
        y: clamp(crop.y + deltaY, 0, bottom - minimumSize),
        height: bottom - clamp(crop.y + deltaY, 0, bottom - minimumSize),
      };
    case "e":
      return { ...crop, width: clamp(right + deltaX, crop.x + minimumSize, 1) - crop.x };
    case "s":
      return { ...crop, height: clamp(bottom + deltaY, crop.y + minimumSize, 1) - crop.y };
    case "w":
      return {
        ...crop,
        x: clamp(crop.x + deltaX, 0, right - minimumSize),
        width: right - clamp(crop.x + deltaX, 0, right - minimumSize),
      };
    default:
      return crop;
  }
}

type FrameCanvasProps = {
  scene: Scene;
  imageUrl: string;
  aspectRatio: AspectRatio;
  palette: Palette;
  videoStyle: string;
  headerFontFamily: FontFamily;
  headerTextSize: number;
  contentFontFamily: FontFamily;
  contentTextSize: number;
  referenceWidth?: number;
  canvasWidth?: number;
  large?: boolean;
  interactive?: boolean;
  cropMode?: boolean;
  selectedElement?: FrameElement | null;
  canvasRef?: Ref<HTMLDivElement>;
  onElementPointerDown?: (
    event: ReactPointerEvent<HTMLElement>,
    element: FrameElement,
    mode: FrameGestureMode,
    handle?: CropHandle,
  ) => void;
  onCanvasPointerMove?: (event: ReactPointerEvent<HTMLDivElement>) => void;
  onCanvasPointerUp?: (event: ReactPointerEvent<HTMLDivElement>) => void;
  onTextChange?: (field: "title" | "caption" | "points", value: string, pointIndex?: number) => void;
  onImageAspectRatio?: (aspectRatio: number) => void;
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
    const editor = editorRef.current;
    editor.focus();
    const range = document.createRange();
    range.selectNodeContents(editor);
    range.collapse(false);
    const selection = window.getSelection();
    selection?.removeAllRanges();
    selection?.addRange(range);

    const handleOutsidePointerDown = (event: PointerEvent) => {
      if (event.target instanceof Node && !editor.contains(event.target)) {
        editor.blur();
      }
    };
    document.addEventListener("pointerdown", handleOutsidePointerDown);
    return () => document.removeEventListener("pointerdown", handleOutsidePointerDown);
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

function MotionGraphicsEditorOverlay({
  scene, aspectRatio, palette, videoStyle, headerFontFamily, headerTextSize,
  contentFontFamily, contentTextSize,
}: {
  scene: Scene;
  aspectRatio: AspectRatio;
  palette: Palette;
  videoStyle: string;
  headerFontFamily: FontFamily;
  headerTextSize: number;
  contentFontFamily: FontFamily;
  contentTextSize: number;
}) {
  const [overlayUrl, setOverlayUrl] = useState("");
  const enabled = Boolean(scene.motion_graphics?.enabled);
  const requestBody = JSON.stringify({
    scene,
    aspect_ratio: aspectRatio,
    video_resolution: "720p",
    video_style: videoStyle,
    palette,
    header_font_family: headerFontFamily,
    header_text_size: headerTextSize,
    content_font_family: contentFontFamily,
    content_text_size: contentTextSize,
  });

  useEffect(() => {
    let cancelled = false;
    let objectUrl = "";
    setOverlayUrl("");
    if (!enabled) return;

    const controller = new AbortController();
    fetch(`${API_URL}/preview-motion-graphics`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: requestBody,
      signal: controller.signal,
      cache: "no-store",
    }).then(async (response) => {
      if (!response.ok) throw new Error("Motion-graphics preview could not be rendered.");
      return response.blob();
    }).then((blob) => {
      if (cancelled) return;
      objectUrl = URL.createObjectURL(blob);
      setOverlayUrl(objectUrl);
    }).catch((error: unknown) => {
      if (!cancelled && !(error instanceof DOMException && error.name === "AbortError")) {
        console.error("Motion-graphics editor preview failed:", error);
      }
    });

    return () => {
      cancelled = true;
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [enabled, requestBody]);

  if (!enabled || !overlayUrl) return null;
  return (
    <img
      className="motion-graphics-editor-overlay"
      src={overlayUrl}
      alt=""
      aria-hidden="true"
      draggable={false}
    />
  );
}

function FrameCanvas({
  scene,
  imageUrl,
  aspectRatio,
  palette,
  videoStyle,
  headerFontFamily,
  headerTextSize,
  contentFontFamily,
  contentTextSize,
  referenceWidth,
  canvasWidth,
  large = false,
  interactive = false,
  cropMode = false,
  selectedElement = null,
  canvasRef,
  onElementPointerDown,
  onCanvasPointerMove,
  onCanvasPointerUp,
  onTextChange,
  onImageAspectRatio,
}: FrameCanvasProps) {
  const previewSize = PREVIEW_SIZE_BY_ASPECT_RATIO[aspectRatio];
  const motionPlan = scene.motion_graphics;
  const panelLayouts: SceneLayout[] = [
    "split_left", "split_right", "image_top", "image_bottom", "square_stack",
    "square_split_left", "square_split_right", "square_split_cards",
    "landscape_split_left", "landscape_split_right", "landscape_image_banner",
    "landscape_split_cards", "portrait_stack", "portrait_split_cards",
    "portrait_image_text_rows",
  ];
  const largeMotionGraphics = Boolean(
    motionPlan?.enabled && motionPlan.placement === "large" && panelLayouts.includes(scene.layout)
  );
  // Image-free large-animation scenes still use their assigned split layout so
  // the editor reserves the same text panel as the Python video renderer.
  const layout = scene.image_filename || largeMotionGraphics ? scene.layout : "full_screen_overlay";
  const isManualLayout = Boolean(scene.image_bounds || scene.text_bounds);
  const imageBounds = scene.image_bounds || getDefaultBounds(layout, "image");
  const textBounds = scene.text_bounds || getDefaultBounds(layout, "text");
  const imageCrop = scene.image_crop || DEFAULT_FRAME_CROP;
  const imageFit = layout === "full_screen_overlay" ? "cover" : "fill";
  const displayedCrop = cropMode ? DEFAULT_FRAME_CROP : imageCrop;
  const cropScale = cropMode
    ? 1
    : imageFit === "cover"
      ? Math.max(1 / displayedCrop.width, 1 / displayedCrop.height)
      : Math.min(1 / displayedCrop.width, 1 / displayedCrop.height);
  const cropTranslateX = 100 * cropScale * (0.5 - displayedCrop.x - displayedCrop.width / 2);
  const cropTranslateY = 100 * cropScale * (0.5 - displayedCrop.y - displayedCrop.height / 2);
  const hasFullImageBackground = layout === "full_screen_overlay" && Boolean(imageUrl);
  const editorMaxWidth = aspectRatio === "9:16" ? 420 : aspectRatio === "1:1" ? 700 : 900;
  const fontScale = previewSize.scale;
  const titleFontSize = Math.max(9, headerTextSize * fontScale) / previewSize.maxWidth;
  const contentFontSize = Math.max(8, contentTextSize * fontScale) / previewSize.maxWidth;
  const canvasRelativeSize = (minimum: number, ratio: number) => {
    if (large && referenceWidth && canvasWidth) {
      const scale = canvasWidth / referenceWidth;
      return `${Math.max(minimum, ratio * referenceWidth) * scale}px`;
    }
    const minSize = large && referenceWidth
      ? `${(minimum / referenceWidth) * 100}cqw`
      : `${minimum}px`;
    return `max(${minSize}, ${ratio * 100}cqw)`;
  };
  const copyFontSize = canvasRelativeSize(16, 16 / previewSize.maxWidth);
  const textPadding = ["square_split_cards", "landscape_image_banner", "landscape_split_cards", "portrait_split_cards"].includes(layout)
    ? 8
    : 12;
  const scaledTextPadding = canvasRelativeSize(textPadding, textPadding / previewSize.maxWidth);
  const canvasStyle: CSSProperties = {
    aspectRatio: `${previewSize.width} / ${previewSize.height}`,
    maxWidth: large ? editorMaxWidth : previewSize.maxWidth,
    containerType: "inline-size",
    backgroundColor: "transparent",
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
        fontSize: canvasRelativeSize(9, titleFontSize),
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
        fontSize: canvasRelativeSize(8, contentFontSize),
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
              fontSize: canvasRelativeSize(8, contentFontSize),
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
        <div
          className="scene-preview-background"
          style={getPaletteBackgroundStyle(palette)}
          aria-hidden="true"
        />
        {imageUrl && !largeMotionGraphics && (
          <div
            className={`manual-frame-element manual-frame-image${interactive && selectedElement === "image" ? " selected" : ""}${cropMode ? " crop-mode" : ""}`}
            style={{ ...boundsStyle(imageBounds), touchAction: interactive ? "none" : "auto" }}
            onPointerDown={interactive && !cropMode ? (event) => onElementPointerDown?.(event, "image", "move") : undefined}
          >
            <Image
              src={imageUrl}
              alt=""
              width={640}
              height={360}
              unoptimized
              onLoad={(event) => {
                const { naturalWidth, naturalHeight } = event.currentTarget;
                if (naturalWidth > 0 && naturalHeight > 0) {
                  onImageAspectRatio?.(naturalWidth / naturalHeight);
                }
              }}
              style={{
                width: "100%",
                height: "100%",
                objectFit: imageFit,
                objectPosition: "50% 50%",
                transform: `translate(${cropTranslateX}%, ${cropTranslateY}%) scale(${cropScale})`,
                transformOrigin: "center",
              }}
            />
            {interactive && cropMode && (
              <div
                className="frame-crop-selection"
                style={{
                  left: `${imageCrop.x * 100}%`,
                  top: `${imageCrop.y * 100}%`,
                  width: `${imageCrop.width * 100}%`,
                  height: `${imageCrop.height * 100}%`,
                }}
                onPointerDown={(event) => onElementPointerDown?.(event, "image", "crop", "move")}
              >
                {CROP_HANDLES.map(({ handle, label }) => (
                  <button
                    key={handle}
                    type="button"
                    className={`frame-crop-handle handle-${handle}`}
                    aria-label={`Adjust crop ${label}`}
                    onPointerDown={(event) => onElementPointerDown?.(event, "image", "crop", handle)}
                  />
                ))}
              </div>
            )}
            {interactive && !cropMode && selectedElement === "image" && CROP_HANDLES.map(({ handle, label }) => (
              <button
                key={handle}
                type="button"
                className={`frame-resize-handle handle-${handle}`}
                aria-label={`Resize image from ${label}`}
                onPointerDown={(event) => onElementPointerDown?.(event, "image", "resize", handle)}
              />
            ))}
          </div>
        )}
        {!imageUrl && !largeMotionGraphics && <div className="scene-preview-empty">Designed text slide</div>}
        <MotionGraphicsEditorOverlay
          scene={scene}
          aspectRatio={aspectRatio}
          palette={palette}
          videoStyle={videoStyle}
          headerFontFamily={headerFontFamily}
          headerTextSize={headerTextSize}
          contentFontFamily={contentFontFamily}
          contentTextSize={contentTextSize}
        />
        <div
          className={`scene-preview-copy manual-frame-element manual-frame-text${interactive && selectedElement === "text" ? " selected" : ""}`}
          style={{
            ...boundsStyle(textBounds),
            boxSizing: "border-box",
            transform: "none",
            overflow: "visible",
            border: "0",
            padding: "0",
            backgroundColor: hasFullImageBackground ? `${palette.background}E0` : "transparent",
            touchAction: interactive ? "none" : "auto",
          }}
          onPointerDown={interactive ? (event) => onElementPointerDown?.(event, "text", "move") : undefined}
        >
          <div
            className="scene-preview-copy-content"
            style={{
              position: "absolute",
              left: scaledTextPadding,
              right: scaledTextPadding,
              top: scaledTextPadding,
              bottom: scaledTextPadding,
              display: "flex",
              flexDirection: "column",
              justifyContent: "center",
              overflow: "hidden",
              minWidth: 0,
              minHeight: 0,
              fontSize: copyFontSize,
            }}
          >
            {textContents}
          </div>
          {interactive && selectedElement === "text" && CROP_HANDLES.map(({ handle, label }) => (
            <button
              key={handle}
              type="button"
              className={`frame-resize-handle handle-${handle}`}
              aria-label={`Resize text box from ${label}`}
              onPointerDown={(event) => onElementPointerDown?.(event, "text", "resize", handle)}
            />
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className={`scene-preview layout-${layout}`} style={canvasStyle}>
      <div
        className="scene-preview-background"
        style={getPaletteBackgroundStyle(palette)}
        aria-hidden="true"
      />
      {imageUrl && !largeMotionGraphics
        ? <Image
            src={imageUrl}
            alt=""
            width={640}
            height={360}
            unoptimized
            onLoad={(event) => {
              const { naturalWidth, naturalHeight } = event.currentTarget;
              if (naturalWidth > 0 && naturalHeight > 0) {
                onImageAspectRatio?.(naturalWidth / naturalHeight);
              }
            }}
          />
        : (!largeMotionGraphics ? <div className="scene-preview-empty">Designed text slide</div> : null)}
      <MotionGraphicsEditorOverlay
        scene={scene}
        aspectRatio={aspectRatio}
        palette={palette}
        videoStyle={videoStyle}
        headerFontFamily={headerFontFamily}
        headerTextSize={headerTextSize}
        contentFontFamily={contentFontFamily}
        contentTextSize={contentTextSize}
      />
      <div
        className="scene-preview-copy"
        style={{
          backgroundColor: hasFullImageBackground ? `${palette.background}E0` : "transparent",
          borderColor: "transparent",
          fontSize: copyFontSize,
          padding: scaledTextPadding,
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

type BatchPreviewProduct = { sno: string; product_name: string };

type ProductInput = {
  legacy?: boolean;
  product_name?: string;
  product_url?: string | null;
  research_sources?: { name: string; url: string }[];
  research_warnings?: string[];
  validated_claims?: { text: string; source?: { name?: string; url?: string }; status?: string }[];
  content_validation?: {
    accepted_claim_count?: number;
    conflicting_claim_count?: number;
    rejected_source_count?: number;
    manual_content_present?: boolean;
    method?: string;
    limitation?: string;
  };
  image_research_sources?: { url?: string; title?: string; page_url?: string }[];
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
  animation_color?: string;
  call_to_action?: string;
  image_files?: string[];
  image_urls?: string[];
  background_music?: boolean;
  background_music_filename?: string | null;
  voiceover?: boolean;
  palette?: Palette;
};

type MotionGraphicElement = {
  type:
    | "line" | "polyline" | "circle" | "ring" | "rectangle" | "arrow" | "dot"
    | "network_topology" | "sound_wave" | "data_flow" | "process_flow"
    | "metric_gauge" | "radial_diagram" | "timeline" | "animated_chart"
    | "comparison_visual" | "interface_mockup" | "exploded_product_view";
  meaning: string;
  points: { x: number; y: number }[];
  center?: { x: number; y: number } | null;
  radius: number;
  color: string;
  width: number;
  delay_seconds: number;
  duration_seconds: number;
  animation: "draw" | "pulse" | "fade" | "move";
  opacity: number;
  keyframes?: {
    time: number; x?: number | null; y?: number | null; scale?: number;
    rotation?: number; opacity?: number | null;
    easing?: "linear" | "ease_in" | "ease_out" | "ease_in_out";
  }[];
  config?: Record<string, unknown>;
};
type MotionRole = "accent" | "highlight" | "surface" | "surface_alt" | "text" | "muted";
type MotionDrawingElement = {
  id: string;
  kind: "line" | "polyline" | "arrow" | "polygon" | "rect" | "rounded_rect" | "ellipse" | "arc" | "text";
  bounds?: FrameBounds | null;
  points?: { x: number; y: number }[];
  text?: string;
  stroke?: string | null;
  fill?: string | null;
  stroke_role?: MotionRole | null;
  fill_role?: MotionRole | null;
  start_angle?: number;
  end_angle?: number;
  stroke_width?: number;
  font_size?: number;
  corner_radius?: number;
  opacity?: number;
  bold?: boolean;
  align?: "left" | "center" | "right";
  appear_at?: number;
};
type MotionGraphicsPlan = {
  enabled: boolean;
  reason: string;
  placement?: "large" | "filler";
  safe_area?: FrameBounds | null;
  elements: MotionGraphicElement[];
  frames?: { time: number; elements: MotionDrawingElement[] }[];
  static_elements?: MotionDrawingElement[];
  duration_seconds?: number;
  concept?: { subject?: string; components?: string[]; action?: string; outcome?: string };
  accent_color?: string | null;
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
  image_stretch?: boolean;
  text_bounds?: FrameBounds | null;
  image_crop?: FrameCrop | null;
  motion_graphics?: MotionGraphicsPlan | null;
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
  handle: CropHandle | null;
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
  background_type?: "solid" | "linear" | "radial";
  background_colors?: string[];
  background_angle?: number;
};

function RenderedScenePreview({
  scene, aspectRatio, videoResolution, videoStyle, palette,
  headerFontFamily, headerTextSize, contentFontFamily, contentTextSize,
}: {
  scene: Scene;
  aspectRatio: AspectRatio;
  videoResolution: VideoResolution;
  videoStyle: string;
  palette: Palette;
  headerFontFamily: FontFamily;
  headerTextSize: number;
  contentFontFamily: FontFamily;
  contentTextSize: number;
}) {
  const [previewUrl, setPreviewUrl] = useState("");
  const [failed, setFailed] = useState(false);
  const requestBody = JSON.stringify({
    scene, aspect_ratio: aspectRatio, video_resolution: videoResolution,
    video_style: videoStyle, palette,
    header_font_family: headerFontFamily, header_text_size: headerTextSize,
    content_font_family: contentFontFamily, content_text_size: contentTextSize,
  });

  useEffect(() => {
    let cancelled = false;
    let objectUrl = "";
    setPreviewUrl("");
    setFailed(false);
    const controller = new AbortController();
    fetch(`${API_URL}/preview-scene`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: requestBody,
      signal: controller.signal,
      cache: "no-store",
    }).then(async (response) => {
      if (!response.ok) throw new Error("Scene preview could not be rendered.");
      return response.blob();
    }).then((blob) => {
      if (cancelled) return;
      objectUrl = URL.createObjectURL(blob);
      setPreviewUrl(objectUrl);
    }).catch((error: unknown) => {
      if (!cancelled && !(error instanceof DOMException && error.name === "AbortError")) setFailed(true);
    });
    return () => {
      cancelled = true;
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [requestBody]);

  return (
    <div className="scene-preview rendered-scene-preview" style={{ aspectRatio: aspectRatio.replace(":", " / ") }} aria-label="Rendered video scene preview">
      {previewUrl
        ? <img src={previewUrl} alt="Rendered scene preview" />
        : <div className="rendered-preview-status">{failed ? "Preview unavailable — check backend" : "Rendering accurate preview…"}</div>}
    </div>
  );
}

function getGradientColors(palette: Palette): string[] {
  const colors = palette.background_colors;
  if (colors?.length === 2 || colors?.length === 3) return colors;
  return [palette.background, palette.accent];
}

function normalizePalette(palette: Partial<Palette>): Palette {
  const background = palette.background || "#111927";
  const accent = palette.accent || "#4B91DC";
  const colors = palette.background_colors?.filter((color) => /^#[0-9A-Fa-f]{6}$/.test(color));
  const angle = palette.background_angle;
  return {
    background,
    accent,
    text: palette.text || "#FAFCFF",
    muted: palette.muted || "#DAE2EB",
    background_type:
      palette.background_type === "linear" || palette.background_type === "radial"
        ? palette.background_type
        : "solid",
    background_colors:
      colors?.length === 2 || colors?.length === 3 ? colors : [background, accent],
    background_angle:
      angle !== undefined && Number.isInteger(angle) && angle >= 0 && angle <= 315 ? angle : 0,
  };
}

function getPaletteBackgroundStyle(palette: Palette): CSSProperties {
  const mode = palette.background_type || "solid";
  const colors = getGradientColors(palette);
  if (mode === "radial") {
    return {
      backgroundColor: palette.background,
      backgroundImage: `radial-gradient(circle, ${colors.join(", ")})`,
    };
  }
  if (mode === "linear") {
    return {
      backgroundColor: palette.background,
      backgroundImage: `linear-gradient(${((palette.background_angle || 0) + 90) % 360}deg, ${colors.join(", ")})`,
    };
  }
  return { backgroundColor: palette.background };
}

function getPaletteWarnings(palette: Palette): string[] {
  const warnings: string[] = [];
  const backgrounds = palette.background_type === "solid"
    ? [palette.background]
    : getGradientColors(palette);
  const titleContrast = Math.min(...backgrounds.map((background) => contrastRatio(palette.text, background)));
  const captionContrast = Math.min(...backgrounds.map((background) => contrastRatio(palette.muted, background)));
  const accentContrast = Math.min(...backgrounds.map((background) => contrastRatio(palette.accent, background)));

  if (titleContrast < 3) {
    warnings.push(`Title text contrast falls to ${titleContrast.toFixed(2)}:1 on the background; WCAG AA recommends at least 3:1 for large text.`);
  }
  if (captionContrast < 4.5) {
    warnings.push(`Caption text contrast falls to ${captionContrast.toFixed(2)}:1 on the background; WCAG AA recommends at least 4.5:1 for normal text.`);
  }
  if (accentContrast < 3) {
    warnings.push(`Accent/background contrast falls to ${accentContrast.toFixed(2)}:1; WCAG recommends at least 3:1 for meaningful non-text elements.`);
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
  token_usage?: {
    input_tokens?: number; output_tokens?: number; thinking_tokens?: number; total_tokens?: number;
    input_cost_usd?: number; output_cost_usd?: number; total_cost_usd?: number; model?: string;
    pricing_tier?: string; usage_records?: number; unreported_responses?: number;
  };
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
  const [productUrl, setProductUrl] = useState("");
  const [draftTokenUsage, setDraftTokenUsage] = useState<HistoryEntry["token_usage"]>({});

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
  const [creationMode, setCreationMode] = useState<"single" | "batch">("single");
  const [excelFile, setExcelFile] = useState<File | null>(null);
  const [imagesZipFile, setImagesZipFile] = useState<File | null>(null);
  const [batchPreviewProducts, setBatchPreviewProducts] = useState<BatchPreviewProduct[]>([]);
  const [batchDurations, setBatchDurations] = useState<Record<string, number>>({});
  const [batchPreviewLoading, setBatchPreviewLoading] = useState(false);
  const [activeBatchId, setActiveBatchId] = useState<string | null>(null);
  const [activeBatchProductId, setActiveBatchProductId] = useState<string | null>(null);
  const [aspectRatio, setAspectRatio] = useState<AspectRatio>("16:9");
  const [videoResolution, setVideoResolution] = useState<VideoResolution>("1080p");
  const [tone, setTone] = useState("Professional");
  const [animationColor, setAnimationColor] = useState("auto");
  const [backgroundMusic, setBackgroundMusic] = useState(true);
  const [audioSource, setAudioSource] = useState<"builtin" | "upload">("builtin");
  const [audioFile, setAudioFile] = useState<File | null>(null);
  const [voiceover, setVoiceover] = useState(true);
  const [images, setImages] = useState<File[]>([]);
  const [phase, setPhase] = useState<"create" | "review">("create");
  const [draftProduct, setDraftProduct] = useState<ProductInput | null>(null);
  const [storyboard, setStoryboard] = useState<Storyboard | null>(null);
  const [editingSceneIndex, setEditingSceneIndex] = useState<number | null>(null);
  const [frameReferenceWidth, setFrameReferenceWidth] = useState<number | null>(null);
  const [frameCanvasWidth, setFrameCanvasWidth] = useState<number | null>(null);
  const [selectedFrameElement, setSelectedFrameElement] = useState<FrameElement | null>(null);
  const [cropMode, setCropMode] = useState(false);
  const [frameGesture, setFrameGesture] = useState<FrameGesture | null>(null);
  const frameCanvasRef = useRef<HTMLDivElement>(null);
  const imageAspectRatios = useRef<Record<string, number>>({});
  useEffect(() => {
    if (editingSceneIndex === null) return;
    const canvas = frameCanvasRef.current;
    if (!canvas) return;

    const measureCanvas = () => setFrameCanvasWidth(canvas.clientWidth);
    measureCanvas();
    const observer = new ResizeObserver(measureCanvas);
    observer.observe(canvas);
    return () => observer.disconnect();
  }, [editingSceneIndex, frameReferenceWidth]);
  const [palette, setPalette] = useState<Palette>({
    background: "#111927",
    accent: "#4B91DC",
    text: "#FAFCFF",
    muted: "#DAE2EB",
    background_type: "solid",
    background_colors: ["#111927", "#4B91DC"],
    background_angle: 0,
  });
  const [imagePreviewUrls, setImagePreviewUrls] = useState<Record<string, string>>({});
  const [manualNarration, setManualNarration] = useState<Record<number, boolean>>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const [history, setHistory] = useState<HistoryEntry[]>([]);
  const [batchHistory, setBatchHistory] = useState<Array<{id:string; name:string; status:string; summary:{total:number; completed:number; rendering:number; generating_storyboards:number; ready_for_review:number; failed:number}}>>([]);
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

  useEffect(() => {
    const savedBatchId = window.localStorage.getItem("product-video-active-batch");
    if (savedBatchId) {
      setActiveBatchId(savedBatchId);
      setCreationMode("batch");
    }
  }, []);

  useEffect(() => {
    if (activeBatchId) {
      window.localStorage.setItem("product-video-active-batch", activeBatchId);
    } else {
      window.localStorage.removeItem("product-video-active-batch");
    }
  }, [activeBatchId]);


  const refreshBatchHistory = useCallback(async () => {
    try {
      const response = await fetch(`${API_URL}/batches`, { cache: "no-store" });
      if (!response.ok) return;
      const result = await response.json();
      setBatchHistory(Array.isArray(result.batches) ? result.batches : []);
    } catch { /* keep the last known batch list visible while offline */ }
  }, []);

  useEffect(() => {
    void refreshBatchHistory();
    const timer = window.setInterval(() => { void refreshBatchHistory(); }, 4000);
    return () => window.clearInterval(timer);
  }, [refreshBatchHistory]);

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
        if (active && result.palette) setPalette(normalizePalette(result.palette as Partial<Palette>));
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
    setCreationMode("single");
    setActiveBatchId(null);
    setActiveBatchProductId(null);
    setExcelFile(null);
    setImagesZipFile(null);
    setBatchPreviewProducts([]);
    setBatchDurations({});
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
    setProductUrl("");
    setDraftTokenUsage({});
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
    imageAspectRatios.current = {};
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
    if (product.palette) setPalette(normalizePalette(product.palette));
    setManualNarration({});
    setImagePreviewUrls({});
    imageAspectRatios.current = {};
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

  function getImageBoundsForLayout(layout: SceneLayout, imageFilename: string, crop?: FrameCrop | null) {
    const bounds = getDefaultBounds(layout, "image");
    const imageAspectRatio = imageAspectRatios.current[imageFilename];
    if (layout === "full_screen_overlay" || !imageAspectRatio) return bounds;
    const visibleCrop = crop || DEFAULT_FRAME_CROP;
    const visibleAspectRatio = imageAspectRatio * (visibleCrop.width / visibleCrop.height);
    return fitBoundsToImageAspect(bounds, aspectRatio, visibleAspectRatio);
  }

  function handleImageAspectRatio(sceneIndex: number, imageAspectRatio: number) {
    const scene = storyboard?.scenes[sceneIndex];
    if (!scene?.image_filename || !Number.isFinite(imageAspectRatio) || imageAspectRatio <= 0) return;
    imageAspectRatios.current[scene.image_filename] = imageAspectRatio;
    if (scene.layout === "full_screen_overlay" || scene.image_stretch) return;
    const crop = scene.image_crop || DEFAULT_FRAME_CROP;
    const visibleAspectRatio = imageAspectRatio * (crop.width / crop.height);
    const bounds = scene.image_bounds || getDefaultBounds(scene.layout, "image");
    const fittedBounds = fitBoundsToImageAspect(bounds, aspectRatio, visibleAspectRatio);
    const unchanged = Math.abs(bounds.x - fittedBounds.x) < 0.0001 &&
      Math.abs(bounds.y - fittedBounds.y) < 0.0001 &&
      Math.abs(bounds.width - fittedBounds.width) < 0.0001 &&
      Math.abs(bounds.height - fittedBounds.height) < 0.0001;
    if (!unchanged) updateScene(sceneIndex, { image_bounds: fittedBounds });
  }

  function openFrameEditor(index: number, referenceWidth: number) {
    if (!storyboard) return;
    const scene = storyboard.scenes[index];
    updateScene(index, {
      image_bounds: scene.image_filename
        ? scene.image_bounds || getImageBoundsForLayout(scene.layout, scene.image_filename, scene.image_crop)
        : null,
      text_bounds: scene.text_bounds || getDefaultBounds(scene.layout, "text"),
    });
    setFrameCanvasWidth(null);
    setFrameReferenceWidth(referenceWidth);
    setEditingSceneIndex(index);
    setSelectedFrameElement(null);
    setCropMode(false);
  }

  function resetFramePositions() {
    if (editingSceneIndex === null || !storyboard) return;
    const scene = storyboard.scenes[editingSceneIndex];
    updateScene(editingSceneIndex, {
      image_bounds: scene.image_filename
        ? getImageBoundsForLayout(scene.layout, scene.image_filename)
        : null,
      image_stretch: false,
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
    handle?: CropHandle,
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
      handle: handle || null,
    });
  }

  function moveFrameGesture(event: ReactPointerEvent<HTMLDivElement>) {
    if (!frameGesture || event.pointerId !== frameGesture.pointerId) return;
    const deltaX = (event.clientX - frameGesture.startX) / frameGesture.canvasWidth;
    const deltaY = (event.clientY - frameGesture.startY) / frameGesture.canvasHeight;
    if (frameGesture.mode === "crop") {
      updateScene(frameGesture.sceneIndex, {
        image_crop: adjustCrop(
          frameGesture.crop,
          frameGesture.handle || "move",
          deltaX / frameGesture.bounds.width,
          deltaY / frameGesture.bounds.height,
        ),
      });
      return;
    }
    const minimumSize = 0.08;
    const start = frameGesture.bounds;
    if (frameGesture.mode === "move") {
      updateScene(frameGesture.sceneIndex, {
        [frameGesture.element === "image" ? "image_bounds" : "text_bounds"]: {
          ...start,
          x: Math.max(0, Math.min(1 - start.width, start.x + deltaX)),
          y: Math.max(0, Math.min(1 - start.height, start.y + deltaY)),
        },
      });
      return;
    }
    const handle = frameGesture.handle || "se";
    let left = start.x;
    let right = start.x + start.width;
    let top = start.y;
    let bottom = start.y + start.height;
    const minimumWidth = Math.min(minimumSize, start.width);
    const minimumHeight = Math.min(minimumSize, start.height);
    if (handle.includes("w")) left = Math.max(0, Math.min(right - minimumWidth, left + deltaX));
    if (handle.includes("e")) right = Math.max(left + minimumWidth, Math.min(1, right + deltaX));
    if (handle.includes("n")) top = Math.max(0, Math.min(bottom - minimumHeight, top + deltaY));
    if (handle.includes("s")) bottom = Math.max(top + minimumHeight, Math.min(1, bottom + deltaY));
    const bounds = { x: left, y: top, width: right - left, height: bottom - top };
    updateScene(frameGesture.sceneIndex, {
      [frameGesture.element === "image" ? "image_bounds" : "text_bounds"]: bounds,
      ...(frameGesture.element === "image" ? { image_stretch: true } : {}),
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

  async function continueToVideoSettings() {
    setError("");
    if (creationMode === "single") {
      if (!productName.trim() || (!description.trim() && !productUrl.trim())) {
        setError("Please enter the product name and either a description or product URL.");
        return;
      }
      setFormStep(2);
      return;
    }

    if (!excelFile || !imagesZipFile) {
      setError("Upload both the Excel product sheet and the product-images ZIP file.");
      return;
    }

    setBatchPreviewLoading(true);
    try {
      const previewForm = new FormData();
      previewForm.append("excel_file", excelFile);
      const response = await fetch(`${API_URL}/batches/preview`, {
        method: "POST",
        body: previewForm,
      });
      if (!response.ok) {
        throw new Error(await readApiError(response, "Could not read products from the Excel file."));
      }
      const result = await response.json();
      const products: BatchPreviewProduct[] = Array.isArray(result.products) ? result.products : [];
      if (!products.length) throw new Error("No products were found in the Excel file.");

      setBatchPreviewProducts(products);
      setBatchDurations((current) => Object.fromEntries(
        products.map((product) => [product.sno, current[product.sno] ?? 20]),
      ));
      setFormStep(2);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not read products from the Excel file.");
    } finally {
      setBatchPreviewLoading(false);
    }
  }

  function renderPaletteControls() {
    const paletteWarnings = getPaletteWarnings(palette);
    const backgroundType = palette.background_type || "solid";
    const gradientColors = getGradientColors(palette);
    const fields: { key: "accent" | "text" | "muted"; label: string }[] = [
      { key: "accent", label: "Accent" },
      { key: "text", label: "Title text" },
      { key: "muted", label: "Caption text" },
    ];
    return (
      <div className="palette-editor">
        <div className="palette-preview" aria-label="Current video palette">
          <span title="Background" style={getPaletteBackgroundStyle(palette)} />
          {fields.map(({ key, label }) => (
            <span key={key} title={`${label}: ${palette[key]}`} style={{ backgroundColor: palette[key] }} />
          ))}
        </div>
        <div className="palette-controls">
          <label>
            <span>Background fill</span>
            <select
              aria-label="Background fill"
              value={backgroundType}
              onChange={(event) => {
                const type = event.target.value as NonNullable<Palette["background_type"]>;
                setPalette((current) => ({
                  ...current,
                  background_type: type,
                  background_colors: getGradientColors(current),
                }));
              }}
            >
              <option value="solid">Solid color</option>
              <option value="linear">Linear gradient</option>
              <option value="radial">Radial gradient</option>
            </select>
          </label>
          {backgroundType === "solid" ? (
            <label>
              <span>Background</span>
              <input
                type="color"
                aria-label="Background color"
                value={palette.background}
                onChange={(event) => setPalette((current) => ({
                  ...current,
                  background: event.target.value,
                  background_colors: [event.target.value, ...getGradientColors(current).slice(1)],
                }))}
              />
            </label>
          ) : (
            <>
              <label>
                <span>Gradient colors</span>
                <select
                  aria-label="Gradient color count"
                  value={gradientColors.length}
                  onChange={(event) => setPalette((current) => {
                    const colors = [...getGradientColors(current)];
                    return {
                      ...current,
                      background_colors: event.target.value === "3"
                        ? [colors[0], colors[1], colors[2] || current.text]
                        : colors.slice(0, 2),
                    };
                  })}
                >
                  <option value="2">2 colors</option>
                  <option value="3">3 colors</option>
                </select>
              </label>
              {gradientColors.map((color, index) => (
                <label key={`gradient-color-${index}`}>
                  <span>Gradient color {index + 1}</span>
                  <input
                    type="color"
                    aria-label={`Gradient color ${index + 1}`}
                    value={color}
                    onChange={(event) => setPalette((current) => {
                      const colors = [...getGradientColors(current)];
                      colors[index] = event.target.value;
                      return {
                        ...current,
                        background: colors[0],
                        background_colors: colors,
                      };
                    })}
                  />
                </label>
              ))}
              {backgroundType === "linear" && (
                <label>
                  <span>Direction</span>
                  <select
                    aria-label="Gradient direction"
                    value={palette.background_angle || 0}
                    onChange={(event) => setPalette((current) => ({
                      ...current,
                      background_angle: Number(event.target.value),
                    }))}
                  >
                    <option value={0}>Left to right</option>
                    <option value={45}>Top-left to bottom-right</option>
                    <option value={90}>Top to bottom</option>
                    <option value={135}>Top-right to bottom-left</option>
                    <option value={180}>Right to left</option>
                    <option value={225}>Bottom-right to top-left</option>
                    <option value={270}>Bottom to top</option>
                    <option value={315}>Bottom-left to top-right</option>
                  </select>
                </label>
              )}
            </>
          )}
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

    if (!productName.trim() || (!description.trim() && !productUrl.trim())) {
      setError("Please enter the product name and either a description or product URL.");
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
      let uploadedImages: string[] = [];
      if (images.length > 0) {
        setProgressStage("Uploading product images...");
        const formData = new FormData();
        images.forEach((image) => formData.append("files", image));
        const uploadResponse = await fetch(`${API_URL}/upload-images`, { method: "POST", body: formData });
        if (!uploadResponse.ok) throw new Error(await readApiError(uploadResponse, "Image upload failed."));
        const uploadResult = await uploadResponse.json();
        uploadedImages = uploadResult.uploaded_images.map((image: { filename: string }) => image.filename);
        if (uploadedImages.length !== images.length) {
          throw new Error("The server did not confirm every uploaded image.");
        }
        const previews: Record<string, string> = {};
        uploadResult.uploaded_images.forEach((image: { filename: string }, index: number) => {
          const selectedFile = images[index];
          if (selectedFile) previews[image.filename] = URL.createObjectURL(selectedFile);
        });
        setImagePreviewUrls(previews);
      } else {
        setImagePreviewUrls({});
      }
      setProgressPercent(10);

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
        product_url: productUrl.trim() || null,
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
        animation_color: animationColor === "auto" ? palette.accent : animationColor,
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
      const resolvedProduct = (storyboardResult.product || productData) as ProductInput;
      setDraftProduct(resolvedProduct);
      setDraftTokenUsage(storyboardResult.token_usage || {});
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

  async function generateBatch() {
    setError("");
    if (!excelFile || !imagesZipFile) {
      setError("Upload both the Excel product sheet and the product-images ZIP file.");
      return;
    }
    if (!batchPreviewProducts.length) {
      setError("Read the Excel product list before generating storyboards.");
      return;
    }
    for (const product of batchPreviewProducts) {
      const productDuration = Number(batchDurations[product.sno]);
      if (!Number.isInteger(productDuration) || productDuration < 5 || productDuration > 240) {
        setError(`Enter a valid duration between 5 and 240 seconds for ${product.product_name}.`);
        return;
      }
    }

    setLoading(true);
    try {
      const formData = new FormData();
      formData.append("excel_file", excelFile);
      formData.append("images_zip", imagesZipFile);
      formData.append("durations", JSON.stringify(batchDurations));

      const response = await fetch(`${API_URL}/batches`, { method: "POST", body: formData });
      if (!response.ok) throw new Error(await readApiError(response, "Could not start batch generation."));
      const result = await response.json();
      setActiveBatchId(result.batch.id);
      setActiveBatchProductId(null);
      setProgressStatus("idle");
      setProgressStage("");
      setGenerationId(null);
      setCreationMode("batch");
      setSelectedEntryId(null);
      setPhase("create");
      setFormStep(1);
      setBatchPreviewProducts([]);
      setBatchDurations({});
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start batch generation.");
    } finally {
      setLoading(false);
    }
  }

  async function approveStoryboard() {
    if (!draftProduct || !storyboard) return;
    if (activeBatchId && activeBatchProductId) {
      setError("");
      setLoading(true);
      try {
        const response = await fetch(
          `${API_URL}/batches/${encodeURIComponent(activeBatchId)}/products/${encodeURIComponent(activeBatchProductId)}/render`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ product: draftProduct, storyboard, palette }),
          },
        );
        if (!response.ok) throw new Error(await readApiError(response, "Could not start rendering this product."));
        setPhase("create");
        setDraftProduct(null);
        setStoryboard(null);
        setActiveBatchProductId(null);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Could not start rendering this product.");
      } finally {
        setLoading(false);
      }
      return;
    }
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
      const requestBody = {
        product: draftProduct,
        storyboard,
        palette,
        ...(editedEntryId ? {} : { token_usage: draftTokenUsage || {} }),
      };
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
        {input.product_url && <div className="saved-input-long"><span>Submitted product URL</span><p><a href={input.product_url} target="_blank" rel="noreferrer">{input.product_url}</a></p></div>}
        {(input.content_validation || input.research_sources?.length || input.research_warnings?.length) && (
          <section className="token-usage-panel product-validation-details">
            <h3>Product information checks</h3>
            <p className="edit-copy-note">
              {input.content_validation?.accepted_claim_count ?? 0} source-supported claims accepted.
              {input.content_validation?.conflicting_claim_count
                ? ` ${input.content_validation.conflicting_claim_count} conflicting claims excluded.`
                : " No numeric conflicts detected."}
              {input.content_validation?.rejected_source_count
                ? ` ${input.content_validation.rejected_source_count} mismatched source(s) rejected.`
                : ""}
            </p>
            {input.content_validation?.limitation && <p className="edit-copy-note">{input.content_validation.limitation}</p>}
            {!!input.research_sources?.length && (
              <div className="saved-input-long"><strong>Research sources</strong>
                {input.research_sources.map((source, index) => (
                  <p key={`${source.url}-${index}`}><a href={source.url} target="_blank" rel="noreferrer">{source.name || source.url}</a></p>
                ))}
              </div>
            )}
            {!!input.research_warnings?.length && (
              <div className="saved-input-long"><strong>Validation warnings</strong>
                {input.research_warnings.map((warning, index) => <p key={index}>{warning}</p>)}
              </div>
            )}
          </section>
        )}
        <div className="saved-input-long"><span>Image files</span><p>{input.image_files?.join(", ") || "No image filenames recorded"}</p></div>
        {input.background_music_filename && (
          <div className="saved-input-long"><span>Custom background audio</span><p>{input.background_music_filename}</p></div>
        )}
        {input.palette && (
          <div className="saved-input-long">
            <span>Video palette</span>
            <div className="saved-palette-swatches">
              <span title="Background" style={getPaletteBackgroundStyle(normalizePalette(input.palette))} />
              <span title={`Accent: ${input.palette.accent}`} style={{ backgroundColor: input.palette.accent }} />
              <span title={`Title text: ${input.palette.text}`} style={{ backgroundColor: input.palette.text }} />
              <span title={`Caption text: ${input.palette.muted}`} style={{ backgroundColor: input.palette.muted }} />
            </div>
          </div>
        )}
      </div>
    );
  }

  function switchCreationMode(mode: "single" | "batch") {
    setCreationMode(mode);
    setSelectedEntryId(null);
    setEditingHistoryEntryId(null);
    setActiveBatchProductId(null);
    setPhase("create");
    setFormStep(1);
    setError("");
    setProgressStatus("idle");
    setProgressStage("");
    setGenerationId(null);
    setDraftProduct(null);
    setStoryboard(null);
    setDraftTokenUsage({});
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

        <div className="sidebar-section-heading"><span>Your batches</span><button className="sidebar-refresh" onClick={() => void refreshBatchHistory()} title="Refresh batches" aria-label="Refresh batches">↻</button></div>
        <div className="sidebar-history-list">
          {batchHistory.length === 0 && <p className="sidebar-hint">Your batch projects will appear here.</p>}
          {batchHistory.map((batch) => (
            <button key={batch.id} className={`history-select-button ${activeBatchId === batch.id && !selectedEntryId ? "active" : ""}`} onClick={() => {
              setActiveBatchId(batch.id); setCreationMode("batch"); setActiveBatchProductId(null);
              setSelectedEntryId(null); setEditingHistoryEntryId(null); setPhase("create");
              setDraftProduct(null); setStoryboard(null); setError("");
            }}>
              <span className="history-item-icon">▦</span>
              <span className="history-item-text"><strong>{batch.name}</strong><small>{batch.summary.completed}/{batch.summary.total} completed · {batch.status.replace(/_/g," ")}</small></span>
            </button>
          ))}
        </div>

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
          {!selectedEntry && phase !== "review" && (
            <div className="creation-mode-tabs" role="group" aria-label="Generation mode">
              <button className={creationMode === "single" ? "active" : ""} onClick={() => switchCreationMode("single")}>Single video</button>
              <button className={creationMode === "batch" ? "active" : ""} onClick={() => switchCreationMode("batch")}>Batch videos</button>
            </div>
          )}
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
              <section className="token-usage-panel">
                <h3>Token usage</h3>
                {selectedEntry.token_usage && (selectedEntry.token_usage.total_tokens || selectedEntry.token_usage.total_cost_usd !== undefined) ? (
                  <>
                    <div className="token-usage-grid">
                      <div><span>Input tokens</span><strong>{Number(selectedEntry.token_usage.input_tokens || 0).toLocaleString()}</strong></div>
                      <div><span>Output tokens (incl. thinking)</span><strong>{Number(selectedEntry.token_usage.output_tokens || 0).toLocaleString()}</strong></div>
                      <div><span>Total tokens</span><strong>{Number(selectedEntry.token_usage.total_tokens || 0).toLocaleString()}</strong></div>
                      <div><span>Estimated total cost (USD)</span><strong>${Number(selectedEntry.token_usage.total_cost_usd || 0).toFixed(8)}</strong></div>
                    </div>
                    <p className="edit-copy-note">
                      {selectedEntry.token_usage.model || "Gemini 3.5 Flash-Lite"} · Standard paid rates:
                      input $0.30 / 1M tokens, output $2.50 / 1M tokens. Thinking tokens are included in output cost.
                      {Number(selectedEntry.token_usage.unreported_responses || 0) > 0
                        ? ` ${selectedEntry.token_usage.unreported_responses} successful response(s) had no usage metadata, so this is a partial cost.`
                        : ""}
                    </p>
                  </>
                ) : <p className="edit-copy-note">Token usage metadata was not returned by Gemini for this video, so its cost cannot be calculated accurately.</p>}
              </section>
              {renderInputDetails(selectedEntry)}
            </section>
          </div>
        ) : activeBatchId && creationMode === "batch" && phase !== "review" ? (
          <BatchWorkspace
            batchId={activeBatchId}
            onHistoryRefresh={() => { void refreshHistory(); void refreshBatchHistory(); }}
            onOpenVideo={(historyId) => {
              void refreshHistory().then((entries) => {
                if (entries.some((entry) => entry.id === historyId)) {
                  setSelectedEntryId(historyId); setPhase("create"); setActiveBatchProductId(null);
                }
              });
            }}
            onFinishBatch={startNewVideo}
            onNewBatch={() => {
              setActiveBatchId(null);
              setActiveBatchProductId(null);
              setExcelFile(null);
              setImagesZipFile(null);
              setBatchPreviewProducts([]);
              setBatchDurations({});
              setFormStep(1);
              setPhase("create");
              setError("");
            }}
            onReview={(item) => {
              setActiveBatchProductId(item.id);
              setProgressStatus("idle");
              setProgressStage("");
              setGenerationId(null);
              setDraftProduct(item.product as ProductInput);
              setStoryboard(item.storyboard as unknown as Storyboard);
              setPalette(normalizePalette(item.palette as Partial<Palette>));
              setManualNarration({});
              setImagePreviewUrls({});
              imageAspectRatios.current = {};
              setPhase("review");
              setError("");
            }}
          />
        ) : phase === "review" && storyboard && draftProduct ? (
          <div className="create-view storyboard-review">
            <div className="create-intro">
              <div className="create-icon">✎</div>
              <h2>{editingHistoryEntryId ? "Edit the rendered video" : activeBatchProductId ? `Review storyboard · Product ${draftProduct.product_name}` : "Review your storyboard"}</h2>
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
              <strong>Product images (uploaded and automatically found)</strong>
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
                      <small title={scene.motion_graphics?.reason || "No additional motion graphics planned."}>
                        {scene.motion_graphics?.enabled ? "AI motion graphics" : "No extra motion graphics"}
                      </small>
                    </div>
                    <button
                      type="button"
                      className="scene-preview-trigger"
                      aria-label={`Open frame editor for scene ${index + 1}`}
                      onClick={(event) => {
                        const previewWidth = event.currentTarget
                          .querySelector<HTMLDivElement>(".scene-preview")?.clientWidth;
                        openFrameEditor(
                          index,
                          previewWidth || PREVIEW_SIZE_BY_ASPECT_RATIO[aspectRatio].maxWidth,
                        );
                      }}
                    >
                      <RenderedScenePreview
                        scene={scene}
                        aspectRatio={aspectRatio}
                        videoResolution={(draftProduct.video_resolution || "720p") as VideoResolution}
                        videoStyle={draftProduct.video_style || "Modern"}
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
                          image_bounds: selectedImage
                            ? getImageBoundsForLayout(scene.layout, selectedImage)
                            : null,
                          image_stretch: false,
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
                        <p>Select an image or text box to show its resize handles. Drag any edge or corner to adjust its size; cropping is a separate image-only tool. Double-click text to edit it, then click away to save.</p>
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
                              image_bounds: scene.image_filename
                                ? getImageBoundsForLayout(selectedLayout, scene.image_filename)
                                : null,
                              image_stretch: false,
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
                          <span className="frame-crop-help">Drag the crop edges or corners.</span>
                        )}
                        {scene.image_crop && (
                          <button
                            className="scene-sync-button"
                            type="button"
                            onClick={() => {
                              updateScene(editingSceneIndex, {
                                image_crop: cropMode ? DEFAULT_FRAME_CROP : null,
                              });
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
                        videoStyle={draftProduct.video_style || "Modern"}
                        headerFontFamily={draftProduct.header_font_family || draftProduct.font_family || headerFontFamily}
                        headerTextSize={draftProduct.header_text_size || draftProduct.text_size || headerTextSize}
                        contentFontFamily={draftProduct.content_font_family || draftProduct.font_family || contentFontFamily}
                        contentTextSize={draftProduct.content_text_size || contentTextSize}
                        referenceWidth={frameReferenceWidth || undefined}
                        canvasWidth={frameCanvasWidth || undefined}
                        onImageAspectRatio={(imageAspectRatio) => {
                          handleImageAspectRatio(editingSceneIndex, imageAspectRatio);
                        }}
                        large
                        interactive
                        cropMode={cropMode}
                        selectedElement={selectedFrameElement}
                        canvasRef={frameCanvasRef}
                        onElementPointerDown={(event, element, mode, handle) => (
                          startFrameGesture(event, editingSceneIndex, element, mode, handle)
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
                  if (activeBatchProductId) {
                    setActiveBatchProductId(null);
                    setDraftProduct(null);
                    setStoryboard(null);
                    setPhase("create");
                    setError("");
                  } else if (editingHistoryEntryId) {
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
                {activeBatchProductId ? "Back to batch" : editingHistoryEntryId ? "Back to video" : "Back to settings"}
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
                <span>1</span><div><strong>{creationMode === "batch" ? "Batch files" : "Product info"}</strong><small>{creationMode === "batch" ? "Excel and image ZIP" : "Details and images"}</small></div>
              </div>
              <div className={`wizard-step-line ${formStep === 2 ? "complete" : ""}`} />
              <div className={`wizard-step ${formStep === 2 ? "active" : ""}`} aria-current={formStep === 2 ? "step" : undefined}>
                <span>2</span><div><strong>{creationMode === "batch" ? "Product durations" : "Video settings"}</strong><small>{creationMode === "batch" ? "Set each product length" : "Style and sound"}</small></div>
              </div>
            </div>

            <div className="create-intro">
              <h2>{formStep === 1
                ? (creationMode === "batch" ? "Set up a product batch" : "Tell us about your product")
                : (creationMode === "batch" ? "Set duration for each product" : "Set up your video")}</h2>
              <p>{formStep === 1
                ? creationMode === "batch"
                  ? "Upload an Excel sheet of products and a ZIP containing a separate S.No folder for each product."
                  : "Add the product details and any optional images for your video."
                : creationMode === "batch"
                  ? "Choose a duration for each product. Storyboards will use the default video settings, which you can change later while reviewing each storyboard."
                  : "Choose the look, typography, colours, and audio settings for this video."}</p>
            </div>

            {formStep === 1 ? (
              <section className="form-panel wizard-panel">
                {creationMode === "batch" ? (
                  <>
                    <div className="form-panel-heading"><span>01</span><h2>Batch input files</h2></div>
                    <div className="batch-excel-heading">
                      <label htmlFor="batch-excel">Product details Excel file <b>*</b></label>
                      <a href="/api/batch-template" download="product-video-batch-template.xlsx">Download Excel template</a>
                    </div>
                    <input id="batch-excel" type="file" accept=".xlsx,.xlsm" onChange={(event) => { setExcelFile(event.target.files?.[0] || null); setBatchPreviewProducts([]); setBatchDurations({}); }} />
                    {excelFile && <p className="selected-images">Selected: {excelFile.name}</p>}
                    <p className="form-help">Required columns: S.No, Product Name and Description. Optional columns: Features, Target Audience and Call to Action.</p>
                    <label htmlFor="batch-images-zip">Product images ZIP file <b>*</b></label>
                    <input id="batch-images-zip" type="file" accept=".zip,application/zip" onChange={(event) => setImagesZipFile(event.target.files?.[0] || null)} />
                    {imagesZipFile && <p className="selected-images">Selected: {imagesZipFile.name}</p>}
                    <p className="form-help">Inside the ZIP, create one folder per product and name each folder with its Excel S.No. Put that product's images directly inside its folder.</p>
                    <p className="image-guidance">Image guideline: provide approximately 1 product image for every 5 seconds of video (for example, about 4 images for a 20-second video). You can choose each product's duration on the next page.</p>
                    <div className="batch-upload-example">
                      <strong>Example ZIP structure</strong>
                      <code>product_images.zip / 1 / image1.jpg, image2.jpg / 2 / image1.jpg / 3 / image1.jpg, image2.jpg</code>
                    </div>
                  </>
                ) : (
                  <>
                <div className="form-panel-heading"><span>01</span><h2>Product information</h2></div>
                <label>Product name <b>*</b></label>
                <input value={productName} onChange={(event) => setProductName(event.target.value)} placeholder="e.g. Wireless Headphones" />

                <label>Product website URL</label>
                <input
                  type="url"
                  value={productUrl}
                  onChange={(event) => setProductUrl(event.target.value)}
                  placeholder="https://example.com/products/..."
                />
                <p className="form-help">We first try this page for product details. If it cannot be read, the system quietly searches other public sources. Website access restrictions are not bypassed.</p>

                <label>Description {!productUrl.trim() && <b>*</b>}</label>
                <textarea value={description} onChange={(event) => setDescription(event.target.value)} placeholder="Optional when a product URL is provided. You can also add your own description..." rows={4} />

                <label>Product features</label>
                <textarea value={features} onChange={(event) => setFeatures(event.target.value)} placeholder={"Enter one feature per line:\nNoise cancellation\nLong battery life\nBluetooth connectivity"} rows={4} />

                <label>Target audience</label>
                <input value={targetAudience} onChange={(event) => setTargetAudience(event.target.value)} placeholder="e.g. Music lovers and professionals" />

                <label>Call to action</label>
                <input value={callToAction} onChange={(event) => setCallToAction(event.target.value)} placeholder="e.g. Shop Now!" />

                <label htmlFor="video-duration">Video duration (seconds)</label>
                <input id="video-duration" type="number" min="5" max="240" value={duration} onChange={(event) => setDuration(Number(event.target.value))} />
                <p className="form-help">Choose a duration from 5 seconds up to 4 minutes.</p>

                <label>Product images (optional)</label>
                <input type="file" accept="image/png,image/jpeg,image/webp" multiple onChange={(event) => setImages(Array.from(event.target.files || []))} />
                {images.length > 0 && <p className="selected-images">{images.length} image(s) selected</p>}
                <p className="image-guidance">Optional: around {recommendedImageCount} images are recommended for a {duration}-second video.</p>
                  </>
                )}
              </section>
            ) : creationMode === "batch" ? (
              <section className="form-panel wizard-panel batch-duration-panel">
                <div className="form-panel-heading"><span>02</span><h2>Product video durations</h2></div>
                <p className="form-help">The product names below were extracted from your Excel sheet. Set a duration for each video; the recommended image count is approximately one image per five seconds.</p>
                <div className="batch-duration-list">
                  {batchPreviewProducts.map((product) => {
                    const productDuration = batchDurations[product.sno] ?? 20;
                    const displayedDuration = Number.isFinite(productDuration) ? productDuration : "";
                    const recommendedImages = Math.max(1, Math.ceil((Number.isFinite(productDuration) ? productDuration : 20) / 5));
                    return (
                      <div className="batch-duration-row" key={product.sno}>
                        <div className="batch-duration-product">
                          <span className="batch-product-number">{product.sno}</span>
                          <div><strong>{product.product_name}</strong><small>Excel S.No. {product.sno}</small></div>
                        </div>
                        <label className="batch-duration-input-label" htmlFor={`batch-duration-${product.sno}`}>
                          Duration (seconds)
                          <input
                            id={`batch-duration-${product.sno}`}
                            type="number"
                            min="5"
                            max="240"
                            step="1"
                            value={displayedDuration}
                            onChange={(event) => setBatchDurations((current) => ({
                              ...current,
                              [product.sno]: event.target.value === "" ? Number.NaN : Number(event.target.value),
                            }))}
                          />
                          <small>Approx. {recommendedImages} image(s) recommended</small>
                        </label>
                      </div>
                    );
                  })}
                </div>
                <p className="form-help">Default video settings will be applied automatically. You can edit the storyboard, palette, typography and other available settings individually during review.</p>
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

                <label htmlFor="animation-color">Animation colour</label>
                <div className="animation-color-control">
                  <select
                    id="animation-color"
                    value={animationColor === "auto" ? "auto" : "custom"}
                    onChange={(event) => {
                      if (event.target.value === "auto") setAnimationColor("auto");
                      else if (animationColor === "auto") setAnimationColor(palette.accent || "#4B91DC");
                    }}
                  >
                    <option value="auto">Automatic (match the video palette)</option>
                    <option value="custom">Choose a colour</option>
                  </select>
                  {animationColor !== "auto" && (
                    <input
                      type="color"
                      aria-label="Choose animation colour"
                      value={animationColor}
                      onChange={(event) => setAnimationColor(event.target.value)}
                    />
                  )}
                </div>
                <p className="form-help">Controls the main colour used by motion graphics only. Text and details will retain enough contrast to stay readable.</p>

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
                <button className="topbar-new-button" onClick={() => { setError(""); setFormStep(1); }} disabled={loading || batchPreviewLoading}>
                  {creationMode === "batch" ? "Back to batch files" : "Back to product info"}
                </button>
              )}
              {formStep === 1 ? (
                <button className="generate-video-button" onClick={() => void continueToVideoSettings()} disabled={batchPreviewLoading}>
                  {batchPreviewLoading
                    ? <><span className="button-spinner" /> Reading Excel products…</>
                    : <>Next: {creationMode === "batch" ? "product durations" : "video settings"} <span aria-hidden="true">→</span></>}
                </button>
              ) : (
                <button className="generate-video-button" onClick={creationMode === "batch" ? generateBatch : generateVideo} disabled={loading}>
                  {loading
                    ? <><span className="button-spinner" /> {creationMode === "batch" ? "Starting batch…" : "Generating storyboard…"}</>
                    : creationMode === "batch" ? <>✦ Generate batch storyboards</> : <>✦ Generate storyboard</>}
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
