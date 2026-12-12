import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { loadCourses } from "@/learn/load";
import CoursePlayer from "@/learn/CoursePlayer";

export async function generateStaticParams() {
  return (await loadCourses()).map((c) => ({ course: c.slug }));
}

export async function generateMetadata({ params }: { params: Promise<{ course: string }> }): Promise<Metadata> {
  const { course } = await params;
  const c = (await loadCourses()).find((x) => x.slug === course);
  return { title: c ? `${c.title} · Training · TransitPulse` : "Training · TransitPulse" };
}

export default async function CoursePage({ params }: { params: Promise<{ course: string }> }) {
  const { course } = await params;
  const c = (await loadCourses()).find((x) => x.slug === course);
  if (!c) notFound();
  return (
    <main className="tp-page">
      <header className="tp-head">
        <p className="tp-eyebrow"><Link href="/learn">Training</Link> · {c.role} · {c.minutes} min</p>
        <h1>{c.title}</h1>
        <p className="tp-lede">{c.blurb}</p>
      </header>
      <CoursePlayer course={c} />
    </main>
  );
}
