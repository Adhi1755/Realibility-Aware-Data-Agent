import { ButtonLink } from "@/components/ui/button";

export default function NotFound() {
  return (
    <div className="grid min-h-dvh place-items-center px-5 text-center">
      <div>
        <p className="font-mono text-sm text-faint">404</p>
        <h1 className="mt-2 text-3xl font-normal">Page not found</h1>
        <ButtonLink href="/" variant="secondary" className="mt-6">Back to RADA</ButtonLink>
      </div>
    </div>
  );
}
