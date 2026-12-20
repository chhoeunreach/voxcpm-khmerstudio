import threading
import unittest

import jobprogress


class TestProgressSpan(unittest.TestCase):
    def test_basic_mapping(self):
        job = {}
        with jobprogress.progress_span(job, 0, 1, "build"):
            report = jobprogress.current()
            self.assertIsNotNone(report)
            report(0.0, "start")
            self.assertEqual(job["progress"], 0.0)
            self.assertEqual(job["detail"], "build · start")

            report(0.5, "middle")
            self.assertEqual(job["progress"], 0.5)
            self.assertEqual(job["detail"], "build · middle")

            report(1.0, "done")
            self.assertEqual(job["progress"], 1.0)
            self.assertEqual(job["detail"], "build · done")

        # After exit, detail is cleared.
        self.assertEqual(job["detail"], "")

    def test_clamping(self):
        job = {}
        with jobprogress.progress_span(job, 0.2, 0.8, "clamp"):
            report = jobprogress.current()
            report(-0.5, "low")
            self.assertEqual(job["progress"], 0.2)

            report(1.5, "high")
            self.assertEqual(job["progress"], 0.8)

    def test_never_backwards(self):
        job = {"progress": 0.1}
        with jobprogress.progress_span(job, 0, 1, "step"):
            report = jobprogress.current()
            report(0.8, "forward")
            self.assertEqual(job["progress"], 0.8)

            report(0.2, "backward")
            # Must not go backwards.
            self.assertEqual(job["progress"], 0.8)

            report(0.9, "forward-again")
            self.assertEqual(job["progress"], 0.9)

    def test_calls_sequence(self):
        # calls=3 shares the lo..hi range across 3 pieces.
        # piece k (0-based, counted by report(..., finished=True) calls)
        # maps frac to lo + (hi-lo)*(k+frac)/N, capped at hi.
        job = {}
        with jobprogress.progress_span(job, 0, 0.9, "work", calls=3):
            report = jobprogress.current()

            # k=0
            report(0.0, "a")
            self.assertEqual(job["progress"], 0.0)

            report(1.0, "a", finished=True)  # completes piece 0
            self.assertEqual(job["progress"], 0.3)

            # k=1
            report(0.5, "b")
            self.assertEqual(job["progress"], 0.45)

            report(1.0, "b", finished=True)  # completes piece 1
            self.assertEqual(job["progress"], 0.6)

            # k=2
            report(0.0, "c")
            self.assertEqual(job["progress"], 0.6)

            report(1.0, "c", finished=True)  # completes piece 2
            self.assertEqual(job["progress"], 0.9)

    def test_detail_joining(self):
        job = {}
        with jobprogress.progress_span(job, 0, 1, "label"):
            report = jobprogress.current()

            # both non-empty: "label · detail"
            report(0.1, "detail")
            self.assertEqual(job["detail"], "label · detail")

        # label only
        job2 = {}
        with jobprogress.progress_span(job2, 0, 1, "label"):
            jobprogress.current()(0.1, "")
            self.assertEqual(job2["detail"], "label")

        # detail only
        job3 = {}
        with jobprogress.progress_span(job3, 0, 1, ""):
            jobprogress.current()(0.1, "detail")
            self.assertEqual(job3["detail"], "detail")

        # both empty
        job4 = {}
        with jobprogress.progress_span(job4, 0, 1, ""):
            jobprogress.current()(0.1, "")
            self.assertEqual(job4["detail"], "")

    def test_nesting_two_levels(self):
        # Nesting: progress_span(None, a, b, label2) inside an outer span maps
        # its 0..1 into a..b of the OUTER span's 0..1, i.e.
        # inner report(f) == outer report(a + (b-a)*f), and the detail passed
        # up is f"{label2} · {detail}".
        job = {}
        with jobprogress.progress_span(job, 0, 1, "L1"):
            outer_report = jobprogress.current()
            outer_report(0.0, "start")
            self.assertEqual(job["progress"], 0.0)

            with jobprogress.progress_span(None, 0.2, 0.6, "L2"):
                # inner report(0.5) => outer report(0.2 + (0.6-0.2)*0.5) = 0.4
                inner_report = jobprogress.current()
                inner_report(0.5, "mid")
                self.assertEqual(job["progress"], 0.4)
                # detail passed up as "L2 · mid", outer adds "L1 · ..."
                self.assertEqual(job["detail"], "L1 · L2 · mid")

                inner_report(0.0, "begin")
                # 0.2 maps to 0.2, but never goes backwards (0.4 > 0.2)
                self.assertEqual(job["progress"], 0.4)

                inner_report(1.0, "end")
                # 0.2 + 0.4*1.0 = 0.6
                self.assertEqual(job["progress"], 0.6)
                self.assertEqual(job["detail"], "L1 · L2 · end")

            # after the inner span exits, the line shows the outer step's label again
            self.assertEqual(job["detail"], "L1")

        # Two levels deep: L1 -> L2 -> L3
        job2 = {}
        with jobprogress.progress_span(job2, 0, 1, "L1"):
            with jobprogress.progress_span(None, 0.0, 0.5, "L2"):
                with jobprogress.progress_span(None, 0.0, 1.0, "L3"):
                    # L3 report(0.5): L3 maps to 0 + 1*0.5 = 0.5 in L2 space,
                    # detail "L3 · leaf". L2 maps 0.0 + (0.5-0.0)*0.5 = 0.25
                    # to L1 space, detail "L2 · L3 · leaf". L1 maps 0.25.
                    jobprogress.current()(0.5, "leaf")
                    self.assertEqual(job2["progress"], 0.25)
                    self.assertEqual(job2["detail"], "L1 · L2 · L3 · leaf")

    def test_cancel_raises(self):
        job = {"cancel": True}
        with jobprogress.progress_span(job, 0, 1, "work"):
            report = jobprogress.current()
            with self.assertRaises(RuntimeError) as ctx:
                report(0.1, "step")
            self.assertEqual(str(ctx.exception), "cancelled")

        # Also cancels when flag becomes truthy mid-span.
        job2 = {}
        with jobprogress.progress_span(job2, 0, 1, "work"):
            report = jobprogress.current()
            report(0.1, "ok")
            self.assertEqual(job2["progress"], 0.1)
            job2["cancel"] = 1  # truthy
            with self.assertRaises(RuntimeError) as ctx:
                report(0.2, "nope")
            self.assertEqual(str(ctx.exception), "cancelled")

    def test_detail_cleared_on_exit(self):
        job = {}
        with jobprogress.progress_span(job, 0, 1, "work"):
            jobprogress.current()(0.5, "busy")
            self.assertEqual(job["detail"], "work · busy")
        self.assertEqual(job["detail"], "")

    def test_detail_cleared_on_exception(self):
        job = {}
        with self.assertRaises(ValueError):
            with jobprogress.progress_span(job, 0, 1, "work"):
                jobprogress.current()(0.5, "busy")
                self.assertEqual(job["detail"], "work · busy")
                raise ValueError("boom")
        # Detail must be cleared even on exception.
        self.assertEqual(job["detail"], "")
        # Progress should remain at the last reported value.
        self.assertEqual(job["progress"], 0.5)

    def test_noop_outside_span(self):
        # report(...) called outside any span is a no-op.
        # current() returns None outside any span.
        self.assertIsNone(jobprogress.current())

        # Module-level report (if exposed) should be a no-op outside spans.
        if hasattr(jobprogress, "report"):
            jobprogress.report(0.5, "nothing")  # must not raise

        # job=None and no outer span: block does nothing, report() is a no-op.
        with jobprogress.progress_span(None, 0, 1, "orphan"):
            fn = jobprogress.current()
            # A span is active; calling report must not raise.
            if fn is not None:
                fn(0.0, "x")
                fn(1.0, "y")
            if hasattr(jobprogress, "report"):
                jobprogress.report(0.5, "z")

        # After exiting the span, current() is None again.
        self.assertIsNone(jobprogress.current())

    def test_thread_isolation(self):
        # Spans are per thread/context (contextvars): a span opened in one
        # thread is not seen by report() in another thread.
        job = {}
        worker_seen = {}
        barrier = threading.Barrier(2)

        def worker():
            # This thread should not see the main thread's span.
            worker_seen["current"] = jobprogress.current()
            worker_seen["current_is_none"] = jobprogress.current() is None
            # Calling module-level report from another thread must be a no-op
            # (it must not affect the main thread's job).
            if hasattr(jobprogress, "report"):
                try:
                    jobprogress.report(0.9, "leak")
                    worker_seen["report_error"] = None
                except Exception as e:
                    worker_seen["report_error"] = e
            # Wait until main thread has checked mid-span state.
            barrier.wait()

        with jobprogress.progress_span(job, 0, 1, "main"):
            report = jobprogress.current()
            report(0.2, "main-step")
            self.assertEqual(job["progress"], 0.2)

            t = threading.Thread(target=worker)
            t.start()
            # Let worker run until it hits the barrier.
            barrier.wait()
            t.join()

            # Worker did not see the span.
            self.assertIsNone(worker_seen["current"])
            self.assertTrue(worker_seen["current_is_none"])
            if "report_error" in worker_seen:
                self.assertIsNone(worker_seen["report_error"])

            # Worker's report must not have changed the main job.
            self.assertEqual(job["progress"], 0.2)
            self.assertEqual(job["detail"], "main · main-step")

            # Main thread's span is still active.
            report(0.4, "still-main")
            self.assertEqual(job["progress"], 0.4)

        self.assertIsNone(jobprogress.current())


class TestCurrentOutsideSpan(unittest.TestCase):
    def test_current_none_outside(self):
        self.assertIsNone(jobprogress.current())


if __name__ == "__main__":
    unittest.main()
