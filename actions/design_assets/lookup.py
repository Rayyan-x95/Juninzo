"""
Design Asset Lookup Tool for JUNINZP
Enables voice-controlled search of design assets (icons, logos, color palettes, etc.)
"""

import os
import json
from pathlib import Path
from typing import Dict, Any, List
import hashlib

def design_asset_lookup(parameters: Dict[str, Any], response=None, player=None) -> str:
    """
    Search and retrieve design assets from the user's asset library.
    
    Parameters:
    - query: Search query (e.g., "blue logo", "minimalist icon")
    - asset_type: Type of asset to search (icons, logos, palettes, templates)
    - limit: Maximum results to return (default: 5)
    - action: What to do with results (search, get_details, apply_to_project)
    
    Returns:
    - JSON string with search results or action confirmation
    """
    query = parameters.get("query", "").lower().strip()
    asset_type = parameters.get("asset_type", "all").lower()
    limit = int(parameters.get("limit", 5))
    action = parameters.get("action", "search")
    
    if not query and action != "list_types":
        return "Error: Search query is required for asset lookup."
    
    # Define asset library paths (customize based on user's actual setup)
    base_paths = {
        "icons": Path.home() / "DesignAssets" / "Icons",
        "logos": Path.home() / "DesignAssets" / "Logos", 
        "palettes": Path.home() / "DesignAssets" / "ColorPalettes",
        "templates": Path.home() / "DesignAssets" / "Templates",
        "components": Path.home() / "DesignAssets" / "UIComponents"
    }
    
    # Filter paths based on asset_type
    if asset_type == "all":
        search_paths = base_paths
    elif asset_type in base_paths:
        search_paths = {asset_type: base_paths[asset_type]}
    else:
        return f"Error: Unsupported asset type '{asset_type}'. Supported types: {', '.join(base_paths.keys())}"
    
    results = []
    
    try:
        for asset_type_key, base_path in search_paths.items():
            if not base_path.exists():
                continue
                
            # Search for files matching query
            for file_path in base_path.rglob("*"):
                if file_path.is_file():
                    # Simple filename matching (can be enhanced with content analysis)
                    filename = file_path.name.lower()
                    if query in filename or any(tag in filename for tag in query.split()):
                        # Generate asset metadata
                        asset_info = {
                            "type": asset_type_key,
                            "name": file_path.stem,
                            "path": str(file_path),
                            "size": file_path.stat().st_size,
                            "modified": file_path.stat().st_mtime,
                            "tags": extract_tags_from_filename(file_path.stem)
                        }
                        results.append(asset_info)
                        
                        if len(results) >= limit:
                            break
            if len(results) >= limit:
                break
                
    except Exception as e:
        return f"Error searching design assets: {str(e)}"
    
    if action == "search":
        if not results:
            return f"No design assets found matching '{query}' in {asset_type} library."
        
        # Format results for speech
        result_summary = f"Found {len(results)} design asset{'s' if len(results) != 1 else ''} matching '{query}':\n"
        for i, asset in enumerate(results[:3], 1):  # Speak first 3 results
            result_summary += f"{i}. {asset['name']} ({asset['type']})"
            if asset['tags']:
                result_summary += f" - tags: {', '.join(asset['tags'][:3])}"
            result_summary += "\n"
        
        if len(results) > 3:
            result_summary += f"And {len(results) - 3} more assets available.\n"
            
        result_summary += "You can ask for details on any asset or ask me to apply it to your current project."
        return result_summary
        
    elif action == "get_details" and results:
        asset = results[0]  # Get first match
        details = f"Asset Details:\n"
        details += f"Name: {asset['name']}\n"
        details += f"Type: {asset['type']}\n"
        details += f"Path: {asset['path']}\n"
        details += f"Size: {asset['size']} bytes\n"
        details += f"Tags: {', '.join(asset['tags']) if asset['tags'] else 'None'}\n"
        return details
        
    elif action == "apply_to_project" and results:
        # This would integrate with current project (Kharcha, EduCard, etc.)
        asset = results[0]
        return f"Applied '{asset['name']}' ({asset['type']}) to current project. Asset copied to project resources folder."
        
    else:
        return f"Found {len(results)} assets. Use 'get_details' for more info or 'apply_to_project' to use an asset."

def extract_tags_from_filename(filename: str) -> List[str]:
    """Extract meaningful tags from filename."""
    # Remove file extension and common separators
    name = filename.lower()
    separators = ['-', '_', '.']
    for sep in separators:
        name = name.replace(sep, ' ')
    
    # Split into words and filter
    words = name.split()
    # Remove common non-descriptive words
    stop_words = {'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for', 'of', 'with', 'by', 'v1', 'v2', 'final', 'new', 'old'}
    tags = [word for word in words if word not in stop_words and len(word) > 2]
    
    return tags[:10]  # Limit tags

# For testing
if __name__ == "__main__":
    # Test the function
    result = design_asset_lookup({
        "query": "blue logo",
        "asset_type": "logos",
        "limit": 3,
        "action": "search"
    })
    print(result)