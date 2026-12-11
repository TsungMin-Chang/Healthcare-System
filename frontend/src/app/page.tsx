"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { HOME } from "@/lib/roles";
import { useAuth } from "@/components/layout/role-provider";

export default function Home() {
  const { user, ready } = useAuth();
  const router = useRouter();
  useEffect(() => {
    if (ready) router.replace(user ? HOME[user.role] : "/login");
  }, [ready, user, router]);
  return null;
}
