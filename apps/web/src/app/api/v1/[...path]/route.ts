import { NextRequest, NextResponse } from "next/server";

const API_ORIGIN = "https://soll-credentials-staging-api.onrender.com";

async function proxy(request: NextRequest) {
  const upstreamUrl = new URL(
    request.nextUrl.pathname + request.nextUrl.search,
    API_ORIGIN,
  );

  const headers = new Headers();
  for (const name of ["accept", "content-type", "cookie", "x-csrf-token", "authorization"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }

  const method = request.method.toUpperCase();
  const body = method === "GET" || method === "HEAD"
    ? undefined
    : await request.arrayBuffer();

  try {
    const upstream = await fetch(upstreamUrl, {
      method,
      headers,
      body,
      cache: "no-store",
      redirect: "manual",
    });

    const responseHeaders = new Headers();
    for (const name of ["content-type", "cache-control", "www-authenticate", "retry-after"]) {
      const value = upstream.headers.get(name);
      if (value) responseHeaders.set(name, value);
    }

    // Forward each cookie separately so the browser stores it on this origin.
    for (const cookie of upstream.headers.getSetCookie()) {
      responseHeaders.append("set-cookie", cookie);
    }

    return new NextResponse(upstream.body, {
      status: upstream.status,
      headers: responseHeaders,
    });
  } catch {
    return NextResponse.json(
      { detail: "The SOLL API is temporarily unavailable." },
      { status: 502 },
    );
  }
}

export {
  proxy as GET,
  proxy as POST,
  proxy as PUT,
  proxy as PATCH,
  proxy as DELETE,
  proxy as OPTIONS,
};
