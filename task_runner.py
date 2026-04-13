"""
Task completion module — start + wait delay + verify
Handles both fresh tasks and previously-started tasks stuck in "verifying" state.
"""
import time

from degen_api import DegenAPI
from session_manager import SessionManager
from config import TASK_VERIFY_DELAY
import logger


class TaskRunner:
    def __init__(self, api: DegenAPI, session_mgr: SessionManager, account_name: str = ""):
        self.api = api
        self.sm = session_mgr
        self.acc = account_name

    def _is_dream_task(self, title: str) -> bool:
        t = title.lower()
        return "dream" in t and "submit" in t

    def _handle_dream_prereq(self):
        """Upload dreams before attempting the Submit Your Dream task"""
        logger.info("📸 Task requires dream uploads, uploading 3 dreams first...", self.acc)
        uploaded = self.api.upload_dreams_for_task(3)
        if uploaded < 3:
            logger.warn(f"Only uploaded {uploaded}/3 dreams, task may fail", self.acc)
        return uploaded

    def run_all_tasks(self) -> int:
        """
        Fetch and complete all available tasks.
        Handles:
        - Fresh tasks (canStart=True, isCompleted=False) → start + verify
        - Stuck tasks (canStart=False, isCompleted=False) → try verify directly
        Returns number of tasks completed.
        """
        tasks = self.api.get_tasks()
        if not tasks:
            logger.warn("No tasks available", self.acc)
            return 0

        completed = 0
        already_done = self.sm.get_completed_tasks()

        # Categorize tasks
        fresh_tasks = []      # Can start fresh
        retry_tasks = []      # Previously started, stuck in verifying

        for t in tasks:
            tid = t.get("_id", "")
            title = t.get("title", "Unknown")
            is_completed = t.get("isCompleted", False)
            can_start = t.get("canStart", True)

            if is_completed or tid in already_done:
                logger.info(f"Task '{title}' already completed, skipping", self.acc)
                continue

            if can_start:
                fresh_tasks.append(t)
            else:
                # Task was started but not completed — try to verify
                retry_tasks.append(t)

        total = len(fresh_tasks) + len(retry_tasks)
        logger.info(f"Found {total} tasks to complete ({len(fresh_tasks)} fresh, {len(retry_tasks)} retry)", self.acc)

        # 1. Handle retry tasks first (previously started, need verify)
        for task in retry_tasks:
            tid = task.get("_id", "")
            title = task.get("title", "Unknown")
            points = task.get("points", 0)

            # Try to verify directly — if it's on cooldown, this will simply fail and we move on.
            time.sleep(2)
            verify_result = self.api.verify_task(tid)
            if verify_result and verify_result.get("success"):
                earned = verify_result.get("pointsEarned", points)
                new_balance = verify_result.get("newBalance", 0)
                logger.task_complete(title, earned, self.acc)
                logger.info(f"New balance: {new_balance} pts", self.acc)
                self.sm.add_completed_task(tid)
                self.sm.set_points(new_balance)
                completed += 1
            else:
                logger.debug(f"Task '{title}' is on cooldown or cannot be verified yet.", self.acc)

            time.sleep(1)

        # 2. Handle fresh tasks
        for task in fresh_tasks:
            tid = task.get("_id", "")
            title = task.get("title", "Unknown")
            points = task.get("points", 0)
            verification_type = task.get("verificationType", "delay")
            delay_seconds = task.get("delaySeconds", 10)

            logger.info(f"Starting task: '{title}' ({points} pts, {verification_type})", self.acc)

            # Special handling: upload dreams before submitting
            if self._is_dream_task(title):
                self._handle_dream_prereq()

            # Start the task
            start_result = self.api.start_task(tid)
            if not start_result or not start_result.get("success"):
                logger.error(f"Failed to start task '{title}'", self.acc)
                continue

            completion = start_result.get("completion", {})
            delay_ms = completion.get("delayMs")

            # Wait for verification
            if verification_type == "delay" and delay_ms:
                wait_time = (delay_ms / 1000) + 2  # Add 2s buffer
                logger.info(f"Waiting {wait_time:.0f}s for verification...", self.acc)
                time.sleep(wait_time)
            elif verification_type == "delay":
                wait_time = delay_seconds + 2
                logger.info(f"Waiting {wait_time}s for verification...", self.acc)
                time.sleep(wait_time)
            else:
                # API verification — small delay
                time.sleep(3)

            # Verify the task
            verify_result = self.api.verify_task(tid)
            if verify_result and verify_result.get("success"):
                earned = verify_result.get("pointsEarned", points)
                new_balance = verify_result.get("newBalance", 0)
                logger.task_complete(title, earned, self.acc)
                logger.info(f"New balance: {new_balance} pts", self.acc)
                self.sm.add_completed_task(tid)
                self.sm.set_points(new_balance)
                completed += 1
            else:
                logger.error(f"Failed to verify task '{title}'", self.acc)

            time.sleep(2)  # Delay between tasks

        return completed

    def run_specific_task(self, task_id: str) -> bool:
        """Complete a specific task by ID"""
        start_result = self.api.start_task(task_id)
        if not start_result or not start_result.get("success"):
            return False

        completion = start_result.get("completion", {})
        delay_ms = completion.get("delayMs")

        if delay_ms:
            time.sleep((delay_ms / 1000) + 2)
        else:
            time.sleep(TASK_VERIFY_DELAY)

        verify_result = self.api.verify_task(task_id)
        if verify_result and verify_result.get("success"):
            self.sm.add_completed_task(task_id)
            return True
        return False
        
    def run_task_by_name(self, title_contains: str) -> bool:
        """Finds and completes a single task containing the logic."""
        tasks = self.api.get_tasks()
        if not tasks:
            return False
            
        target = None
        for t in tasks:
            if title_contains.lower() in t.get("title", "").lower():
                # We skip checking isCompleted here because backend could have 'isCompleted' False but it's stuck. 
                # Let's check our local SM
                tid = t.get("_id", "")
                if t.get("isCompleted") or tid in self.sm.get_completed_tasks():
                    continue
                target = t
                break
                
        if not target:
            logger.info(f"Task containing '{title_contains}' already completed or not found.", self.acc)
            return False
            
        tid = target.get("_id", "")
        title = target.get("title", "Unknown")
        points = target.get("points", 0)
        
        logger.info(f"Starting specific task: '{title}' ({points} pts)", self.acc)
        # If it cannot start, it is likely on cooldown or stuck in verifying.
        if not target.get("canStart", True):
            time.sleep(1)
            verify_res = self.api.verify_task(tid)
            if verify_res and verify_res.get("success"):
                logger.task_complete(title, verify_res.get("pointsEarned", points), self.acc)
                self.sm.add_completed_task(tid)
                return True
            else:
                logger.warn(f"Task '{title}' is on cooldown or cannot be started right now.", self.acc)
                return False
                
        # If we can start the task, we generate the dreams first!
        if self._is_dream_task(title):
            self._handle_dream_prereq()
                
        start_result = self.api.start_task(tid)
        if not start_result or not start_result.get("success"):
            logger.error(f"Failed to start task '{title}'", self.acc)
            return False
            
        completion = start_result.get("completion", {})
        delay_ms = completion.get("delayMs", 2000)
        if delay_ms:
            time.sleep((delay_ms / 1000) + 2)
        else:
            time.sleep(3)
            
        verify_result = self.api.verify_task(tid)
        if verify_result and verify_result.get("success"):
            earned = verify_result.get("pointsEarned", points)
            new_balance = verify_result.get("newBalance", 0)
            logger.task_complete(title, earned, self.acc)
            logger.info(f"New balance: {new_balance} pts", self.acc)
            self.sm.add_completed_task(tid)
            self.sm.set_points(new_balance)
            return True
            
        logger.error(f"Failed to verify task '{title}'", self.acc)
        return False
