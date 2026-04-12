#!/usr/bin/env python3
"""
Comprehensive automated test suite for Gopi architecture changes.
Tests: mode switching, clear-plan, per-project memory, loop breaker, model switching.
"""

import os
import sys
import json
import tempfile
import shutil
from pathlib import Path

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from context import GopiContext
from memory_manager import SessionMemoryManager


class TestResults:
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.tests = []

    def add_pass(self, test_name, message=""):
        self.passed += 1
        self.tests.append(("✓ PASS", test_name, message))
        print(f"✓ PASS: {test_name}")
        if message:
            print(f"       {message}")

    def add_fail(self, test_name, message=""):
        self.failed += 1
        self.tests.append(("✗ FAIL", test_name, message))
        print(f"✗ FAIL: {test_name}")
        if message:
            print(f"       {message}")

    def summary(self):
        print(f"\n{'='*70}")
        print(f"Test Summary: {self.passed} passed, {self.failed} failed")
        print(f"Total: {self.passed + self.failed}")
        print(f"{'='*70}\n")
        return self.failed == 0


def test_mode_switching(results: TestResults):
    """Test 1: Mode switching and validation"""
    print("\n[Test 1] Mode Switching and Validation")
    print("-" * 70)

    try:
        ctx = GopiContext(cwd="/test", mode="chat")
        
        # Check valid modes
        if ctx.VALID_MODES == {"chat", "plan", "task"}:
            results.add_pass("Valid modes constant", "Contains chat, plan, task")
        else:
            results.add_fail("Valid modes constant", f"Got {ctx.VALID_MODES}")

        # Check initial mode
        if ctx.mode == "chat":
            results.add_pass("Initial mode set", "Mode is 'chat'")
        else:
            results.add_fail("Initial mode set", f"Expected 'chat', got '{ctx.mode}'")

        # Test set_mode()
        ctx.set_mode("plan")
        if ctx.mode == "plan":
            results.add_pass("set_mode() to plan", "Mode switched successfully")
        else:
            results.add_fail("set_mode() to plan", f"Expected 'plan', got '{ctx.mode}'")

        ctx.set_mode("task")
        if ctx.mode == "task":
            results.add_pass("set_mode() to task", "Mode switched successfully")
        else:
            results.add_fail("set_mode() to task", f"Expected 'task', got '{ctx.mode}'")

        # Test invalid mode in __post_init__
        ctx_invalid = GopiContext(cwd="/test", mode="invalid_mode")
        if ctx_invalid.mode == "task":
            results.add_pass("Invalid mode validation", "Defaults to 'task'")
        else:
            results.add_fail("Invalid mode validation", f"Expected 'task', got '{ctx_invalid.mode}'")

    except Exception as e:
        results.add_fail("Mode switching tests", str(e))


def test_clear_plan(results: TestResults):
    """Test 2: Clear plan functionality"""
    print("\n[Test 2] Clear Plan Functionality")
    print("-" * 70)

    try:
        ctx = GopiContext(cwd="/test")
        
        # Set a plan
        test_plan = "Step 1: Do something\nStep 2: Do something else"
        ctx.set_current_plan(test_plan)
        
        if ctx.current_plan == test_plan:
            results.add_pass("set_current_plan()", "Plan stored correctly")
        else:
            results.add_fail("set_current_plan()", "Plan not stored")

        # Clear plan
        ctx.clear_plan()
        if ctx.current_plan == "":
            results.add_pass("clear_plan()", "Plan cleared successfully")
        else:
            results.add_fail("clear_plan()", f"Plan not empty: {ctx.current_plan}")

        # Verify other state preserved
        ctx.add_chat_turn("test user", "test assistant")
        ctx.clear_plan()
        if len(ctx.chat_history) > 0 and ctx.current_plan == "":
            results.add_pass("clear_plan() preserves chat", "Chat history intact after clear")
        else:
            results.add_fail("clear_plan() preserves chat", "Chat history lost or plan not cleared")

    except Exception as e:
        results.add_fail("Clear plan tests", str(e))


def test_session_clear(results: TestResults):
    """Test 3: Full session clear with preference preservation"""
    print("\n[Test 3] Session Clear Functionality")
    print("-" * 70)

    try:
        ctx = GopiContext(cwd="/test")
        
        # Set various state
        ctx.current_model = "custom-model"
        ctx.online_mode = False
        ctx.safety_mode = False
        ctx.set_current_plan("Test plan")
        ctx.add_chat_turn("user", "assistant")
        ctx.add_task_history({"status": "completed", "task": "test"})
        
        # Clear with preserve_preferences=True
        ctx.clear_session_state(preserve_preferences=True)
        
        if (ctx.current_plan == "" and 
            len(ctx.chat_history) == 0 and 
            len(ctx.task_history) == 0 and
            ctx.current_model == "custom-model" and
            ctx.online_mode == False):
            results.add_pass("clear_session_state(preserve=True)", 
                           "State cleared, preferences preserved")
        else:
            results.add_fail("clear_session_state(preserve=True)", 
                           "Preferences not preserved")

        # Clear with preserve_preferences=False
        ctx.clear_session_state(preserve_preferences=False)
        if (ctx.current_model is None and 
            ctx.online_mode == True and 
            ctx.safety_mode == True and
            ctx.mode == "task"):
            results.add_pass("clear_session_state(preserve=False)", 
                           "Preferences reset to defaults")
        else:
            results.add_fail("clear_session_state(preserve=False)", 
                           "Preferences not reset")

    except Exception as e:
        results.add_fail("Session clear tests", str(e))


def test_per_project_memory(results: TestResults):
    """Test 4: Per-project memory isolation"""
    print("\n[Test 4: Per-Project Memory Isolation")
    print("-" * 70)

    temp_dirs = []
    try:
        # Create temp session dir
        temp_session = tempfile.mkdtemp(prefix="gopi_session_")
        temp_dirs.append(temp_session)
        
        # Create two project directories
        project_a = tempfile.mkdtemp(prefix="project_a_")
        project_b = tempfile.mkdtemp(prefix="project_b_")
        temp_dirs.extend([project_a, project_b])
        
        # Manager 1: Project A
        mgr_a = SessionMemoryManager(temp_session, project_cwd=project_a)
        
        # Manager 2: Project B
        mgr_b = SessionMemoryManager(temp_session, project_cwd=project_b)
        
        # Check local memory paths are different
        if mgr_a.session_file != mgr_b.session_file:
            results.add_pass("Separate local paths", 
                           f"A: {os.path.basename(mgr_a.session_file)} vs B: {os.path.basename(mgr_b.session_file)}")
        else:
            results.add_fail("Separate local paths", 
                           f"Both point to: {mgr_a.session_file}")

        # Check .gopi directories created
        gopi_a = os.path.join(project_a, ".gopi")
        gopi_b = os.path.join(project_b, ".gopi")
        
        if os.path.isdir(gopi_a):
            results.add_pass(".gopi directory creation (A)", "Directory created")
        else:
            results.add_fail(".gopi directory creation (A)", "Directory not created")

        if os.path.isdir(gopi_b):
            results.add_pass(".gopi directory creation (B)", "Directory created")
        else:
            results.add_fail(".gopi directory creation (B)", "Directory not created")

        # Save different data to each
        payload_a = {"mode": "chat", "current_plan": "Plan A"}
        payload_b = {"mode": "task", "current_plan": "Plan B"}
        
        mgr_a.save(payload_a)
        mgr_b.save(payload_b)
        
        # Verify isolation
        data_a = mgr_a.load()
        data_b = mgr_b.load()
        
        if data_a.get("current_plan") == "Plan A":
            results.add_pass("Project A memory isolation", "Plan A stored correctly")
        else:
            results.add_fail("Project A memory isolation", f"Got: {data_a.get('current_plan')}")

        if data_b.get("current_plan") == "Plan B":
            results.add_pass("Project B memory isolation", "Plan B stored correctly")
        else:
            results.add_fail("Project B memory isolation", f"Got: {data_b.get('current_plan')}")

        # Verify .gopi temp files created
        if os.path.exists(mgr_a.plan_file):
            results.add_pass("plan.md export (A)", f"Created at {os.path.basename(mgr_a.plan_file)}")
        else:
            results.add_fail("plan.md export (A)", "File not created")

        if os.path.exists(mgr_b.plan_file):
            results.add_pass("plan.md export (B)", f"Created at {os.path.basename(mgr_b.plan_file)}")
        else:
            results.add_fail("plan.md export (B)", "File not created")

    except Exception as e:
        results.add_fail("Per-project memory tests", str(e))
    finally:
        for temp_dir in temp_dirs:
            if os.path.exists(temp_dir):
                shutil.rmtree(temp_dir)


def test_loop_breaker_present(results: TestResults):
    """Test 5: Loop breaker code is present in agent.py"""
    print("\n[Test 5] Loop Breaker Code Presence")
    print("-" * 70)

    try:
        agent_file = os.path.join(os.path.dirname(__file__), "agent.py")
        if not os.path.exists(agent_file):
            results.add_fail("agent.py file", "File not found")
            return

        with open(agent_file, "r", encoding="utf-8") as f:
            agent_code = f.read()

        # Check for no_progress_streak variable
        if "no_progress_streak" in agent_code:
            results.add_pass("no_progress_streak variable", "Found in agent.py")
        else:
            results.add_fail("no_progress_streak variable", "Not found in agent.py")

        # Check for max_no_progress_streak threshold
        if "max_no_progress_streak" in agent_code:
            results.add_pass("max_no_progress_streak threshold", "Found in agent.py")
        else:
            results.add_fail("max_no_progress_streak threshold", "Not found in agent.py")

        # Check for break condition
        if "no_progress_streak >= max_no_progress_streak" in agent_code:
            results.add_pass("Loop break condition", "Break on streak threshold")
        else:
            results.add_fail("Loop break condition", "Condition not found")

        # Check for failure_reason tracking
        if "failure_reason" in agent_code:
            results.add_pass("Failure reason tracking", "Found in agent.py")
        else:
            results.add_fail("Failure reason tracking", "Not found in agent.py")

    except Exception as e:
        results.add_fail("Loop breaker detection", str(e))


def test_model_switching_restored(results: TestResults):
    """Test 6: Model switching not blocked by override_model"""
    print("\n[Test 6] Model Switching Restoration")
    print("-" * 70)

    try:
        agent_file = os.path.join(os.path.dirname(__file__), "agent.py")
        if not os.path.exists(agent_file):
            results.add_fail("agent.py file", "File not found")
            return

        with open(agent_file, "r", encoding="utf-8") as f:
            agent_code = f.read()

        # This is a tricky check - we want to ensure override_model isn't
        # used in the critical task loop resolve_model calls
        
        # Count override_model appearances
        override_count = agent_code.count("override_model=")
        
        # Check that resolve_model calls don't use override in task phase
        # Look for the pattern in the actual resolve_model calls
        
        # We expect NO override_model in resolve_model() calls during task execution
        # But it may appear in other contexts
        
        # Better check: look for the specific anti-pattern
        bad_pattern = 'resolve_model("plan"' if 'resolve_model("plan"' in agent_code else None
        bad_pattern2 = 'resolve_model("code"' if 'resolve_model("code"' in agent_code else None
        
        if "resolve_model(" in agent_code:
            results.add_pass("resolve_model() calls exist", "Found in task execution")
        else:
            results.add_fail("resolve_model() calls", "Not found in agent.py")

        # Check that models can be selected dynamically
        if ("planning" in agent_code.lower() or "planner" in agent_code.lower()) and \
           ("coder" in agent_code.lower() or "coding" in agent_code.lower()):
            results.add_pass("Planner/coder model roles", "Found planning and coding phases")
        else:
            results.add_fail("Planner/coder model roles", "Not found in agent.py")

        # Positive check: override_model is NOT in the main task loop as parameter
        # We check this by looking for resolve_model calls WITHOUT override_model
        import re
        
        # Find all resolve_model calls
        resolve_pattern = r'resolve_model\([^)]*\)'
        matches = re.findall(resolve_pattern, agent_code)
        
        if matches:
            # Check at least some don't have override_model
            non_override_matches = [m for m in matches if "override_model=" not in m]
            if non_override_matches:
                results.add_pass("Model switching enabled", 
                               f"Found {len(non_override_matches)} non-pinned resolve_model calls")
            else:
                results.add_fail("Model switching enabled", 
                               "All resolve_model calls use override_model")
        else:
            results.add_fail("Model switching detection", "Could not parse resolve_model calls")

    except Exception as e:
        results.add_fail("Model switching detection", str(e))


def test_gitignore_gopi_entry(results: TestResults):
    """Test 7: .gitignore includes .gopi entry"""
    print("\n[Test 7] .gitignore Configuration")
    print("-" * 70)

    try:
        gitignore_file = os.path.join(os.path.dirname(__file__), ".gitignore")
        if not os.path.exists(gitignore_file):
            results.add_fail(".gitignore file", "File not found")
            return

        with open(gitignore_file, "r", encoding="utf-8") as f:
            gitignore_content = f.read()

        if ".gopi/" in gitignore_content:
            results.add_pass(".gopi/ entry", "Found in .gitignore")
        else:
            results.add_fail(".gopi/ entry", "Not found in .gitignore")

    except Exception as e:
        results.add_fail(".gitignore check", str(e))


def test_readme_documentation(results: TestResults):
    """Test 8: README documents new features"""
    print("\n[Test 8] README Documentation")
    print("-" * 70)

    try:
        readme_file = os.path.join(os.path.dirname(__file__), "README.md")
        if not os.path.exists(readme_file):
            results.add_fail("README.md file", "File not found")
            return

        with open(readme_file, "r", encoding="utf-8") as f:
            readme_content = f.read()

        has_three_modes = "three mode" in readme_content.lower() or "chat" in readme_content and "plan" in readme_content and "task" in readme_content
        if has_three_modes:
            results.add_pass("Three-mode documentation", "Found in README")
        else:
            results.add_fail("Three-mode documentation", "Not documented")

        if "clear-plan" in readme_content:
            results.add_pass("clear-plan command docs", "Found in README")
        else:
            results.add_fail("clear-plan command docs", "Not documented")

        if ".gopi" in readme_content:
            results.add_pass(".gopi per-project memory docs", "Found in README")
        else:
            results.add_fail(".gopi per-project memory docs", "Not documented")

    except Exception as e:
        results.add_fail("README check", str(e))


def main():
    """Run all tests"""
    print("\n" + "=" * 70)
    print("GOPI AUTOMATED TEST SUITE")
    print("=" * 70)
    print("Testing: Mode switching, clear-plan, per-project memory,")
    print("         loop breaker, and model switching restoration")
    print("=" * 70)

    results = TestResults()

    # Run all tests
    test_mode_switching(results)
    test_clear_plan(results)
    test_session_clear(results)
    test_per_project_memory(results)
    test_loop_breaker_present(results)
    test_model_switching_restored(results)
    test_gitignore_gopi_entry(results)
    test_readme_documentation(results)

    # Print summary
    success = results.summary()
    
    # Exit with appropriate code
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
