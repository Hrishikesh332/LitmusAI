import BottomNav from "@/components/BottomNav";
import RecentChecks from "@/components/RecentChecks";
import UrlForm from "@/components/UrlForm";

export default function Home() {
  return (
    <>
      <main className="relative mx-auto flex min-h-dvh w-full max-w-[680px] flex-col justify-center px-4 pb-32 pt-16 sm:px-6">
        <div
          aria-hidden="true"
          className="bg-grid mask-fade pointer-events-none absolute inset-x-[-50vw] top-0 h-[720px]"
        />
        <div className="relative">
          <p className="label animate-reveal text-accent">Vendor due diligence</p>
          <h1 className="mt-4 animate-reveal text-[2.5rem] font-semibold leading-[1.05] tracking-[-0.025em] [animation-delay:60ms] sm:text-[56px]">
            Does this vendor check out?
          </h1>
          <p className="mt-4 animate-reveal text-lg text-muted [animation-delay:120ms]">
            Fact-checks a software vendor’s claims and tests its website for security and compliance gaps.
          </p>
          <div className="mt-10 animate-reveal [animation-delay:180ms]">
            <UrlForm showExamples autoFocus />
            <RecentChecks />
          </div>
        </div>
      </main>
      <BottomNav />
    </>
  );
}
