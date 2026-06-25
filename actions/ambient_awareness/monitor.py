"""
Ambient Awareness & Silent Actions for Juninzo
Monitors time, active window, clipboard and performs helpful actions automatically.
"""

import time
import threading
from datetime import datetime, time as dt_time
from core.tool_registry import TOOL_HANDLERS
import logging

logger = logging.getLogger(__name__)

class AmbientAwarenessMonitor:
    def __init__(self, ui, speak_func=None):
        self.ui = ui
        self.speak = speak_func
        self.running = False
        self.thread = None
        
        # State tracking
        self.last_time_check = None
        self.last_window = None
        self.last_clipboard = None
        
        # Configuration - these could be made configurable
        self.standup_time = dt_time(10, 0)  # 10:00 AM
        self.standup_link = "https://meet.google.com/your-standup-link"  # Configure as needed
        
    def start(self):
        """Start the ambient awareness monitoring thread"""
        if self.running:
            return
            
        self.running = True
        self.thread = threading.Thread(target=self._monitor_loop, daemon=True)
        self.thread.start()
        logger.info("Ambient awareness monitor started")
        
    def stop(self):
        """Stop the monitoring thread"""
        self.running = False
        if self.thread:
            self.thread.join(timeout=1)
        logger.info("Ambient awareness monitor stopped")
        
    def _monitor_loop(self):
        """Main monitoring loop - runs every 30 seconds"""
        while self.running:
            try:
                self._check_time_based_actions()
                self._check_window_changes()
                self._check_clipboard_changes()
                time.sleep(30)  # Check every 30 seconds
            except Exception as e:
                logger.error(f"Error in ambient awareness monitor: {e}")
                time.sleep(5)  # Short pause on error
                
    def _check_time_based_actions(self):
        """Check for time-based actions like standup reminders"""
        now = datetime.now().time()
        
        # Check if it's standup time (within 1 minute window)
        if (now.hour == self.standup_time.hour and 
            now.minute == self.standup_time.minute):
            
            # Avoid repeated triggers
            if self.last_time_check is None or \
               (datetime.now() - self.last_time_check).seconds > 60:
                
                self.last_time_check = datetime.now()
                self._trigger_standup_reminder()
                
    def _trigger_standup_reminder(self):
        """Trigger standup reminder"""
        if self.speak:
            self.speak("Stand-up link ready, sir.")
        # Optionally open the link via dashboard or system
        logger.info("Triggered standup reminder")
        
    def _check_window_changes(self):
        """Check if active window changed and respond appropriately"""
        try:
            # Use the get_active_window tool
            handler = TOOL_HANDLERS.get("get_active_window")
            if handler:
                result = handler({}, self.ui, self.speak)
            else:
                result = "Could not find get_active_window tool"
            
            # Extract window title from result
            if "Active window:" in result:
                current_window = result.replace("Active window: ", "").strip()
                
                if current_window != self.last_window and current_window != "Unknown window":
                    self.last_window = current_window
                    self._handle_window_change(current_window)
                    
        except Exception as e:
            logger.debug(f"Could not get active window: {e}")
            
    def _handle_window_change(self, window_title):
        """Handle specific window changes"""
        window_lower = window_title.lower()
        
        # Example: When Android Studio is opened, offer project health check
        if "android studio" in window_lower:
            if self.speak:
                # Only speak once per session to avoid annoyance
                if not hasattr(self, '_android_studio_notified'):
                    self.speak("Android Studio detected. Project health available on request.")
                    self._android_studio_notified = True
                    
        # Example: When Figma is opened, offer design system lookup
        elif "figma" in window_lower:
            if self.speak:
                if not hasattr(self, '_figma_notified'):
                    self.speak("Figma active. Design system tokens accessible.")
                    self._figma_notified = True
                    
        # Reset flags when switching away from these apps
        elif hasattr(self, '_android_studio_notified') and "android studio" not in window_lower:
            delattr(self, '_android_studio_notified')
        elif hasattr(self, '_figma_notified') and "figma" not in window_lower:
            delattr(self, '_figma_notified')
            
    def _check_clipboard_changes(self):
        """Check clipboard for interesting content (error traces, etc.)"""
        try:
            handler = TOOL_HANDLERS.get("get_clipboard")
            if handler:
                result = handler({}, self.ui, self.speak)
            else:
                result = "Could not find get_clipboard tool"
            
            if "Clipboard content:" in result:
                content = result.replace("Clipboard content: ", "").strip()
                
                # Ignore empty or same content
                if content and content != self.last_clipboard and content != "(empty)":
                    self.last_clipboard = content
                    self._handle_clipboard_content(content)
                    
        except Exception as e:
            logger.debug(f"Could not get clipboard: {e}")
            
    def _handle_clipboard_content(self, content):
        """Handle clipboard content - detect error traces, etc."""
        # Detect if it looks like a stack trace or error
        error_indicators = [
            "Exception", "Error:", "Traceback", "failed", 
            "FATAL", "error:", "at ", "\\n at "
        ]
        
        if any(indicator in content for indicator in error_indicators):
            if len(content) > 50:  # Only for substantial content
                if self.speak:
                    self.speak("Clipboard contains error trace. Would you like me to analyze it?")
                logger.info("Detected potential error trace in clipboard")
                
        # Could also detect long URLs, code snippets, etc.
        elif content.startswith("http") and len(content) > 20:
            if self.speak:
                # Only suggest opening if it's a dev-related URL
                if any(domain in content for domain in ["github.com", "gitlab.com", "figma.com", "notion.so"]):
                    self.speak("Development URL detected in clipboard.")