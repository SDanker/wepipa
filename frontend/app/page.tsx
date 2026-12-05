"use client";

import { useApp } from "@/components/AppProvider";
import Uploader from "@/components/Uploader";

export default function Home() {
  const { t } = useApp();

  return (
    <div className="send-layout">
      <div className="send-intro">
        <h1>{t("sendHeading")}</h1>
        <p>{t("sendDescription")}</p>
      </div>
      <div className="min-w-0"><Uploader /></div>
    </div>
  );
}
