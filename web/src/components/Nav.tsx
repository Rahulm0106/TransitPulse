"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import styles from "./Nav.module.css";

const links = [
  { href: "/", label: "Overview" },
  { href: "/map", label: "Live map" },
  { href: "/ridership", label: "Ridership" },
  { href: "/routes", label: "Routes & fleet" },
  { href: "/anomalies", label: "Anomalies" },
  { href: "/quality", label: "Data quality" },
  { href: "/pipeline", label: "How it works" },
];

export default function Nav() {
  const path = usePathname();
  return (
    <header className={styles.bar}>
      <nav className={styles.nav} aria-label="Main">
        <Link href="/" className={styles.brand}>TransitPulse</Link>
        <ul>
          {links.map((l) => (
            <li key={l.href}>
              <Link href={l.href} aria-current={path === l.href ? "page" : undefined}>{l.label}</Link>
            </li>
          ))}
        </ul>
      </nav>
    </header>
  );
}
