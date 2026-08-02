import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { SystemDiagram } from "@/components/architecture/system-diagram";
import { ProvidersPanel } from "@/components/architecture/providers-panel";
import { Tradeoffs } from "@/components/architecture/tradeoffs";

export const metadata = {
  title: "Architecture — Solana Analytics",
  description: "System design, provider fallthrough chain, and live provider health.",
};

export default function ArchitecturePage() {
  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-6 px-4 py-6 sm:px-6 sm:py-8">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Architecture</h1>
        <p className="mt-1 max-w-2xl text-sm text-muted-foreground sm:text-base">
          How a request actually moves through this system — and where it degrades on purpose.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Request path</CardTitle>
        </CardHeader>
        <CardContent>
          <SystemDiagram />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Live provider status</CardTitle>
        </CardHeader>
        <CardContent>
          <ProvidersPanel />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Tradeoffs, and what I&apos;d change at scale</CardTitle>
        </CardHeader>
        <CardContent>
          <Tradeoffs />
        </CardContent>
      </Card>
    </div>
  );
}
