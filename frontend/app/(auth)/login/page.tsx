import type { Metadata } from "next";
import { Suspense } from "react";

import { AuthForm } from "@/components/shell/auth-form";

export const metadata: Metadata = { title: "Sign in" };

export default function LoginPage() {
  return (
    <Suspense fallback={<div className="panel h-80 animate-pulse" />}>
      <AuthForm mode="login" />
    </Suspense>
  );
}
