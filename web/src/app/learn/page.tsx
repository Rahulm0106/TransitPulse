import type { Metadata } from "next";
import Link from "next/link";
import { loadCourses } from "@/learn/load";
import { CourseProgress } from "@/learn/CoursePlayer";
import styles from "@/learn/Learn.module.css";

export const metadata: Metadata = { title: "Training · TransitPulse" };

export default async function LearnIndex() {
  const courses = await loadCourses();
  return (
    <main className="tp-page">
      <header className="tp-head">
        <p className="tp-eyebrow">Training · four short courses</p>
        <h1>Learn it by your job.</h1>
        <p className="tp-lede">
          Each course takes under ten minutes: three lessons that walk through the live pages, a five-question quiz and a
          checklist of what to do next. Lessons and answers are built from the same data as the pages.
        </p>
      </header>
      <section className={styles.cards} aria-label="Courses">
        {courses.map((c) => (
          <Link key={c.slug} href={`/learn/${c.slug}`} className={styles.card}>
            <span className="tp-eyebrow">{c.role} · {c.minutes} min</span>
            <h2>{c.title}</h2>
            <p>{c.blurb}</p>
            <CourseProgress slug={c.slug} lessons={c.lessons.length} />
            <span className={styles.go}>Start the course →</span>
          </Link>
        ))}
      </section>
      <p className="tp-note">Progress is saved in your browser only. The fleet data in the lessons is simulated; ridership and routes are real CTA data.</p>
    </main>
  );
}
