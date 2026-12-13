import type { Metadata } from "next";
import { Suspense } from "react";

import { AuthForm } from "@/components/shell/auth-form";

export const metadata: Metadata = { title: "Create account" };

export default function RegisterPage() {
  return (
    <Suspense fallback={<div className="panel h-96 animate-pulse" />}>
      <AuthForm mode="register" />
    </Suspense>
  );
}
