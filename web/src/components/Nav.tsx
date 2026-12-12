"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import styles from "./Nav.module.css";

const groups = [
  { title: "Briefing", links: [{ href: "/", label: "Today's briefing" }] },
  { title: "Plan service", links: [{ href: "/ridership", label: "Ridership recovery" }, { href: "/routes", label: "Routes & fleet" }] },
  { title: "Run the fleet", links: [{ href: "/map", label: "Live map" }] },
  { title: "Learn", links: [{ href: "/learn", label: "Training courses" }] },
  { title: "Trust the data", links: [{ href: "/anomalies", label: "Anomalies" }, { href: "/quality", label: "Data quality" }, { href: "/pipeline", label: "How it works" }] },
];

export default function Nav() {
  const path = usePathname();
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => { window.removeEventListener("keydown", onKey); document.body.style.overflow = ""; };
  }, [open]);
  return (
    <>
    <header className={styles.bar}>
      <Link href="/" className={styles.brand}><span className={styles.mark} aria-hidden="true">TP</span>TransitPulse</Link>
      <button type="button" className={styles.menuBtn} aria-expanded={open} aria-controls="tp-drawer" onClick={() => setOpen((o) => !o)}>
        <span aria-hidden="true" className={styles.burger} />Menu
      </button>
    </header>
    <div className={`${styles.scrim} ${open ? styles.scrimOn : ""}`} onClick={() => setOpen(false)} aria-hidden="true" />
    <aside id="tp-drawer" className={`${styles.side} ${open ? styles.open : ""}`}>
      <Link href="/" className={styles.brand}>
        <span className={styles.mark} aria-hidden="true">TP</span>
        <span>TransitPulse<small>Service &amp; fleet analytics</small></span>
      </Link>
      <nav className={styles.nav} aria-label="Main">
        {groups.map((g) => (
          <div key={g.title} className={styles.group}>
            <p className={styles.title}>{g.title}</p>
            <ul>
              {g.links.map((l) => (
                <li key={l.href}>
                  <Link href={l.href} onClick={() => setOpen(false)} aria-current={path === l.href || (l.href !== "/" && path.startsWith(l.href + "/")) ? "page" : undefined}>{l.label}</Link>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>
      <p className={styles.legend}><i className={styles.real} />Real CTA data<br /><i className={styles.sim} />Simulated fleet</p>
    </aside>
    </>
  );
}
