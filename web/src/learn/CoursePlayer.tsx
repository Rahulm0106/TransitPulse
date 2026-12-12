"use client";

import Link from "next/link";
import RouteBadge from "@/components/RouteBadge";
import type { Course } from "./courses";
import { EMPTY, save, useSaved } from "./progress";
import styles from "./Learn.module.css";

export default function CoursePlayer({ course }: { course: Course }) {
  const saved = useSaved(course.slug);
  const update = (patch: Partial<typeof EMPTY>) => save(course.slug, { ...saved, ...patch });
  const answered = course.quiz.filter((q) => saved.answers[q.id] !== undefined).length;
  const score = course.quiz.filter((q) => saved.answers[q.id] === q.answer).length;
  const toggle = <T,>(list: T[], v: T) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);

  return (
    <div className={styles.course}>
      <section className="tp-section" aria-label="Lessons">
        <h2>Lessons</h2>
        <ol className={styles.lessons}>
          {course.lessons.map((l, i) => {
            const done = saved.lessons.includes(l.id);
            return (
              <li key={l.id} className={done ? styles.done : ""}>
                <div className={styles.num} aria-hidden="true">{i + 1}</div>
                <div className={styles.body}>
                  <h3>{l.title}</h3>
                  {l.paragraphs.map((p, j) => <p key={j}>{p}</p>)}
                  <div className={styles.row}>
                    <Link href={l.link.href}>{l.link.label} →</Link>
                    <label className={styles.check}>
                      <input type="checkbox" checked={done} onChange={() => update({ lessons: toggle(saved.lessons, l.id) })} />
                      Mark as read
                    </label>
                  </div>
                </div>
              </li>
            );
          })}
        </ol>
      </section>

      <section className="tp-section" aria-label="Quiz">
        <h2>Check what you learned</h2>
        <p className="tp-note">Five questions. The answers come from the same data as the pages, so they stay correct when the data changes.</p>
        {course.quiz.map((q, qi) => {
          const picked = saved.answers[q.id];
          const right = saved.submitted && picked === q.answer;
          const wrong = saved.submitted && picked !== undefined && picked !== q.answer;
          return (
            <fieldset key={q.id} className={`${styles.q} ${right ? styles.right : ""} ${wrong ? styles.wrong : ""}`} disabled={saved.submitted}>
              <legend><span className={styles.qn}>{qi + 1}</span>{q.q}</legend>
              {q.options.map((o, oi) => (
                <label key={oi} className={styles.opt}>
                  <input type="radio" name={q.id} checked={picked === oi} onChange={() => update({ answers: { ...saved.answers, [q.id]: oi } })} />
                  <span>{o}</span>
                </label>
              ))}
              {saved.submitted && <p className={styles.why}><b>{right ? "Correct." : `Answer: ${q.options[q.answer]}.`}</b> {q.why}</p>}
            </fieldset>
          );
        })}
        <div className={styles.row} aria-live="polite">
          {!saved.submitted ? (
            <button type="button" className="tp-btn" disabled={answered < course.quiz.length} onClick={() => update({ submitted: true })}>
              Check answers {answered < course.quiz.length ? `(${answered} of ${course.quiz.length} answered)` : ""}
            </button>
          ) : (
            <>
              <strong className={styles.score}>{score} of {course.quiz.length} correct</strong>
              <button type="button" className="tp-btn ghost" onClick={() => update({ answers: {}, submitted: false })}>Try again</button>
            </>
          )}
        </div>
      </section>

      <section className="tp-section" aria-label="Checklist">
        <h2>What to do with it</h2>
        <ul className={styles.list}>
          {course.checklist.map((c, i) => (
            <li key={i}>
              <label className={styles.check}>
                <input type="checkbox" checked={saved.checklist.includes(i)} onChange={() => update({ checklist: toggle(saved.checklist, i) })} />
                <span>{c}</span>
              </label>
            </li>
          ))}
        </ul>
        <p className="tp-note">Progress is saved in this browser only. Nothing is sent anywhere.</p>
      </section>
    </div>
  );
}

export function CourseProgress({ slug, lessons }: { slug: string; lessons: number }) {
  const s = useSaved(slug);
  const read = s.lessons.length;
  return (
    <span className={styles.meta} data-testid={`progress-${slug}`}>
      {read} of {lessons} lessons read{s.submitted ? " · quiz done" : ""}
    </span>
  );
}

export { RouteBadge };
