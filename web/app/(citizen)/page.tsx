import { redirect } from "next/navigation";

/** `/` is the PWA's install/start_url shell; the actual entry point is the persona chooser. */
export default function CitizenHome() {
  redirect("/citizen/start");
}
