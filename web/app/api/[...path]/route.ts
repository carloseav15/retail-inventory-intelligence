import { NextRequest } from "next/server";
const read =
  /^stores(?:\/[1-9]\d*\/(?:inventory|scorecard|trend|sessions|imports|readings|orders|products|search-queue(?:\.csv)?|reconciliation(?:\/history\/[A-Za-z0-9-]+)?))?$/;
async function proxy(
  req: NextRequest,
  { params }: { params: Promise<{ path: string[] }> },
) {
  const path = (await params).path.join("/");
  const post = req.method === "POST";
  if (!(post ? /^stores\/[1-9]\d*\/ask$/.test(path) : read.test(path)))
    return new Response(null, { status: 404 });
  if (
    post &&
    (req.headers.get("origin") !== "http://" + req.headers.get("host") ||
      !req.headers.get("content-type")?.startsWith("application/json"))
  )
    return new Response(null, { status: 403 });
  const { RII_API_URL, RII_WEB_TOKEN } = process.env;
  if (!RII_API_URL || !RII_WEB_TOKEN)
    return Response.json(
      { detail: "Start the demo with web_demo.py." },
      { status: 503 },
    );
  try {
    const api = await fetch(RII_API_URL + "/" + path + req.nextUrl.search, {
      method: req.method,
      headers: {
        Authorization: "Bearer " + RII_WEB_TOKEN,
        "Content-Type": "application/json",
      },
      body: post ? await req.text() : undefined,
      redirect: "error",
      cache: "no-store",
      signal: AbortSignal.timeout(40000),
    });
    const headers = new Headers({ "Cache-Control": "private, no-store" });
    for (const key of ["content-type", "content-disposition", "retry-after"]) {
      const value = api.headers.get(key);
      if (value) headers.set(key, value);
    }
    return new Response(api.body, { status: api.status, headers });
  } catch {
    return Response.json(
      { detail: "Unable to reach the inventory service." },
      { status: 502 },
    );
  }
}
export { proxy as GET, proxy as POST };
