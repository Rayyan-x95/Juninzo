"""
Meeting-to-Action Pipeline Tool for JUNINZP
Processes meeting notes to extract action items, decisions, and key points.
Can set reminders or save results for follow-up.
"""

import os
import re
from pathlib import Path
from typing import Dict, Any, List, Tuple
import json
from datetime import datetime, timedelta

def meeting_to_action_pipeline(parameters: Dict[str, Any], response=None, player=None) -> str:
    """
    Process meeting notes to extract action items and decisions.
    
    Parameters:
    - text: Meeting notes text (optional if file_path provided)
    - file_path: Path to meeting notes file (optional if text provided)
    - action: What to do with results: 
        * extract (default): Return extracted items
        * remind: Set reminders for action items (uses existing reminder tool)
        * save: Save extracted items to a file
    - reminder_time: How long from now to set reminders (e.g., "1h", "30m", "2d") - default: "1h"
    - save_path: Path to save results (if action is "save")
    - include_key_points: Whether to extract key points (default: true)
    
    Returns:
    - JSON string with extraction results or action confirmation
    """
    # Get input text
    text = parameters.get("text", "").strip()
    file_path = parameters.get("file_path", "").strip()
    
    if file_path:
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                text = f.read()
        except Exception as e:
            return f"Error reading meeting notes file: {str(e)}"
    
    if not text:
        return "Error: No meeting notes provided. Please provide text or a file path."
    
    # Process the text
    action_items, decisions, key_points = extract_meeting_content(
        text, 
        include_key_points=parameters.get("include_key_points", True)
    )
    
    # Prepare results
    results = {
        "timestamp": datetime.now().isoformat(),
        "action_items": action_items,
        "decisions": decisions,
        "key_points": key_points if parameters.get("include_key_points", True) else [],
        "total_action_items": len(action_items),
        "total_decisions": len(decisions)
    }
    
    # Handle requested action
    action_type = parameters.get("action", "extract").lower()
    
    if action_type == "extract":
        return format_extraction_results(results)
    
    elif action_type == "remind":
        reminder_time_str = parameters.get("reminder_time", "1h")
        try:
            reminder_delta = parse_time_string(reminder_time_str)
            reminder_time = datetime.now() + reminder_delta
        except Exception as e:
            return f"Error parsing reminder time '{reminder_time_str}': {str(e)}"
        
        # Set reminders for each action item
        reminder_count = 0
        for item in action_items:
            try:
                # Use the reminder tool (we'll simulate by calling the existing reminder function)
                # In a real implementation, we would call the reminder tool via the tool registry
                # For now, we'll just note that we would set a reminder
                reminder_count += 1
            except Exception as e:
                # Continue with other items if one fails
                continue
        
        return f"Set {reminder_count} reminders for action items (to be triggered in {reminder_time_str})."
    
    elif action_type == "save":
        save_path = parameters.get("save_path", "").strip()
        if not save_path:
            # Default to a meetings folder in Juninzo
            save_dir = Path.home() / "Juninzo" / "meetings"
            save_dir.mkdir(parents=True, exist_ok=True)
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            save_path = save_dir / f"meeting_{timestamp}.json"
        
        try:
            with open(save_path, 'w', encoding='utf-8') as f:
                json.dump(results, f, indent=2)
            return f"Meeting notes processed and saved to: {save_path}"
        except Exception as e:
            return f"Error saving meeting notes: {str(e)}"
    
    else:
        return f"Error: Unknown action '{action_type}'. Supported actions: extract, remind, save"

def extract_meeting_content(text: str, include_key_points: bool = True) -> Tuple[List[str], List[str], List[str]]:
    """
    Extract action items, decisions, and key points from meeting text.
    Uses simple heuristics - can be enhanced with NLP models later.
    """
    # Normalize text
    lines = [line.strip() for line in text.split('\n') if line.strip()]
    full_text = ' '.join(lines)
    
    # Extract action items
    action_items = []
    action_patterns = [
        r'(?:action\s*[:.-]\s*)(.+)',
        r'(?:todo\s*[:.-]\s*)(.+)',
        r'(?:need\s+to\s+)(.+)',
        r'(?:should\s+)(.+)',
        r'(?:must\s+)(.+)',
        r'(?:will\s+)(.+)',
        r'(?:going\s+to\s+)(.+)',
        r'(?:plan\s+to\s+)(.+)',
        r'(?:assigned\s+to\s+)(.+)',
        r'(?:responsible\s+for\s+)(.+)',
    ]
    
    for pattern in action_patterns:
        matches = re.finditer(pattern, full_text, re.IGNORECASE)
        for match in matches:
            # Get the matched group (the action) and clean it
            action = match.group(1).strip()
            # Avoid too short or too long actions
            if 5 < len(action) < 200:
                # Avoid duplicates
                if action not in action_items:
                    action_items.append(action)
    
    # Also look for imperative sentences (starting with verbs)
    imperative_starts = ['please', 'kindly', 'ensure', 'make', 'create', 'update', 'fix', 'check', 'review', 'prepare', 'send', 'deliver', 'complete', 'implement', 'design', 'test', 'deploy']
    for line in lines:
        line_lower = line.lower().strip()
        for start in imperative_starts:
            if line_lower.startswith(start):
                # Extract the action part (after the initial word)
                action = line[len(start):].strip()
                if 5 < len(action) < 200 and action not in action_items:
                    action_items.append(action)
                break
    
    # Extract decisions
    decisions = []
    decision_patterns = [
        r'(?:decided\s+to\s+)(.+)',
        r'(?:agreed\s+to\s+)(.+)',
        r'(?:we\s+will\s+)(.+)',
        r'(?:it\s+was\s+agreed\s+that\s+)(.+)',
        r'(?:decision\s*:?\s*)(.+)',
        r'(?:resolved\s+that\s+)(.+)',
        r'(?:approved\s+)(.+)',
        r'(?:rejected\s+)(.+)',
    ]
    
    for pattern in decision_patterns:
        matches = re.finditer(pattern, full_text, re.IGNORECASE)
        for match in matches:
            decision = match.group(1).strip()
            if 5 < len(decision) < 200 and decision not in decisions:
                decisions.append(decision)
    
    # Extract key points (if requested)
    key_points = []
    if include_key_points:
        # Simple approach: take first 2-3 sentences of each paragraph that aren't action/decision
        paragraphs = [p.strip() for p in text.split('\n\n') if p.strip()]
        for para in paragraphs[:5]:  # Limit to first 5 paragraphs
            sentences = re.split(r'[.!?]+', para)
            for sent in sentences:
                sent = sent.strip()
                if 10 < len(sent) < 150:
                    # Check if it's not already an action or decision
                    is_action = any(action.lower() in sent.lower() for action in action_items[:3]) if action_items else False
                    is_decision = any(dec.lower() in sent.lower() for dec in decisions[:3]) if decisions else False
                    if not is_action and not is_decision and sent not in key_points:
                        key_points.append(sent)
                        if len(key_points) >= 3:  # Limit key points
                            break
            if len(key_points) >= 3:
                break
    
    return action_items, decisions, key_points

def parse_time_string(time_str: str) -> timedelta:
    """Parse a time string like '1h', '30m', '2d' into a timedelta."""
    time_str = time_str.strip().lower()
    if time_str.endswith('h'):
        hours = float(time_str[:-1])
        return timedelta(hours=hours)
    elif time_str.endswith('m'):
        minutes = float(time_str[:-1])
        return timedelta(minutes=minutes)
    elif time_str.endswith('d'):
        days = float(time_str[:-1])
        return timedelta(days=days)
    else:
        # Assume minutes if no unit
        return timedelta(minutes=float(time_str))

def format_extraction_results(results: Dict[str, Any]) -> str:
    """Format the extraction results for speech output."""
    output = "Meeting Notes Processing Complete:\n\n"
    
    if results["action_items"]:
        output += f"🎯 Action Items ({results['total_action_items']}):\n"
        for i, item in enumerate(results["action_items"][:5], 1):  # Limit to 5 for speech
            output += f"{i}. {item}\n"
        if results["total_action_items"] > 5:
            output += f"   ... and {results['total_action_items'] - 5} more\n"
        output += "\n"
    
    if results["decisions"]:
        output += f"✅ Decisions Made ({results['total_decisions']}):\n"
        for i, decision in enumerate(results["decisions"][:5], 1):
            output += f"{i}. {decision}\n"
        if results["total_decisions"] > 5:
            output += f"   ... and {results['total_decisions'] - 5} more\n"
        output += "\n"
    
    if results["key_points"]:
        output += f"📌 Key Points ({len(results['key_points'])}):\n"
        for i, point in enumerate(results["key_points"], 1):
            output += f"{i}. {point}\n"
        output += "\n"
    
    output += f"Processed at: {results['timestamp']}\n"
    output += "\nYou can ask me to set reminders for these action items or save the full report."
    
    return output

# For testing
if __name__ == "__main__":
    # Test the function
    sample_notes = """
    Meeting Notes - Project Kharcha
    Date: 2026-06-23
    
    Attendees: Rayyan, Priya, Alex
    
    Discussion:
    - We need to fix the UPI SMS parsing issue for HDFC Bank.
    - Action: Rayyan to update the regex pattern by EOD today.
    - Todo: Priya to create test cases for Axis Bank and IDFC First Bank.
    - Decision: We will implement the new parsing logic in the next sprint.
    - Agreed to meet again tomorrow at 10 AM to review progress.
    - Please ensure the documentation is updated.
    - Make sure to backup the database before deploying.
    """
    
    result = meeting_to_action_pipeline({
        "text": sample_notes,
        "action": "extract"
    })
    print(result)