import Link from "next/link";

export default function NotFound() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-3 px-4 text-center">
      <div className="label-caps">404</div>
      <h1 className="text-xl font-semibold">Page not found</h1>
      <p className="max-w-sm text-sm text-muted-foreground">The page you requested does not exist in QuantEdge.</p>
      <Link href="/overview" className="text-sm text-primary hover:underline">
        Back to overview
      </Link>
    </div>
  );
}
