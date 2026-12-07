import { readFile } from "node:fs/promises";
import path from "node:path";

export async function GET() {
  try {
    const filePath = path.join(process.cwd(), "public", "product-video-batch-template.xlsx");
    const file = await readFile(filePath);

    return new Response(new Uint8Array(file), {
      status: 200,
      headers: {
        "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "Content-Disposition": 'attachment; filename="product-video-batch-template.xlsx"',
        "Content-Length": String(file.byteLength),
        "Cache-Control": "no-store",
      },
    });
  } catch (error) {
    console.error("Failed to serve batch Excel template:", error);
    return Response.json(
      { error: "The Excel template is currently unavailable." },
      { status: 500 },
    );
  }
}
