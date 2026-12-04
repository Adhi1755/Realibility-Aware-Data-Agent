import { ArrowRight } from "lucide-react";
import { Contrast } from "@/components/landing/contrast";
import { Features } from "@/components/landing/features";
import { Hero } from "@/components/landing/hero";
import { Marquee } from "@/components/landing/marquee";
import { Method } from "@/components/landing/method";
import { ReportPreview } from "@/components/landing/report-preview";
import { ButtonLink } from "@/components/ui/button";
import { FloatField } from "@/components/ui/float-field";

export default function LandingPage() {
  return (
    <>
      <Hero />
      <Marquee />
      <Features />
      <Method />
      <div id="evidence"><ReportPreview /></div>
      <Contrast />
      <section className="relative overflow-hidden bg-surface">
        <FloatField density={45} />
        <div className="relative mx-auto max-w-4xl px-5 py-32 text-center">
          <h2 className="display text-[clamp(2.2rem,6vw,4.4rem)]">Upload your data. Ask a question. <span className="text-aurora">See the proof.</span></h2>
          <ButtonLink href="/signin" size="lg" className="mt-10 rounded-full">Start an analysis <ArrowRight className="size-4" aria-hidden /></ButtonLink>
        </div>
      </section>
    </>
  );
}
