import { Activity } from "lucide-react";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="relative flex min-h-screen flex-col items-center justify-center overflow-hidden px-4 py-10">
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 opacity-60"
        style={{
          background:
            "radial-gradient(60rem 30rem at 15% -10%, rgba(76,201,232,0.10), transparent 60%), radial-gradient(50rem 30rem at 110% 110%, rgba(169,139,245,0.10), transparent 60%)",
        }}
      />
      <div className="relative w-full max-w-sm">
        <div className="mb-6 flex items-center justify-center gap-2">
          <span className="grid size-9 place-items-center rounded-md bg-primary/15 text-primary">
            <Activity className="size-5" aria-hidden />
          </span>
          <span className="text-lg font-semibold tracking-tight">QuantEdge</span>
        </div>
        {children}
        <p className="mt-6 text-center text-[11px] leading-relaxed text-muted-foreground">
          QuantEdge is an educational quantitative research and simulated trading platform. Its forecasts and analytics are uncertain, are not guaranteed
          investment returns, and are not personalized investment recommendations. Paper trading uses virtual capital only.
        </p>
      </div>
    </div>
  );
}
