import { Button } from "../components/ui/button";
import { useLoad } from "../hooks/useLoad";
import { getAbout } from "../services/about";
import type { ReactNode } from "react";
import { Radar, ShieldCheck, Database } from "lucide-react";

export default function GuestHome() {
  const { data: about } = useLoad(getAbout)
  return (
    <div className="min-h-screen flex items-center justify-center bg-background px-6">
      <div className="max-w-xl text-center space-y-6">
        <h1 className="text-3xl font-semibold">
          Save and compare web pages through Tor
        </h1>

        <p className="text-muted-foreground text-sm">
          ForensiScrape saves public web pages, mainly onion sites, for authorised
          security research, and shows which of them may belong together.
        </p>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-sm">
          <Feature icon={<Radar />} text="Pages fetched through Tor" />
          <Feature icon={<ShieldCheck />} text="Time and hash recorded for every page" />
          <Feature icon={<Database />} text="Related sites as leads to check" />
        </div>

        <div className="flex justify-center gap-3 pt-4">
          <Button
            onClick={() => {
              window.history.pushState({}, '', '/login')
              window.dispatchEvent(new PopStateEvent('popstate'))
            }}
          >
            Login
          </Button>
          {about?.registration_open && (
            <Button
              variant="secondary"
              onClick={() => {
                window.history.pushState({}, '', '/register')
                window.dispatchEvent(new PopStateEvent('popstate'))
              }}
            >
              Sign Up
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}

function Feature({ icon, text }: { icon: ReactNode; text: string }) {
  return (
    <div className="flex flex-col items-center gap-2 p-3 border rounded-md">
      <div className="text-link">{icon}</div>
      <span className="text-xs text-center">{text}</span>
    </div>
  );
}
