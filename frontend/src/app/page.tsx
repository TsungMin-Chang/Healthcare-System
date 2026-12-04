"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { HOME } from "@/lib/roles";
import { useRole } from "@/components/layout/role-provider";

export default function Home() {
  const { role } = useRole();
  const router = useRouter();
  useEffect(() => router.replace(HOME[role]), [role, router]);
  return null;
}
