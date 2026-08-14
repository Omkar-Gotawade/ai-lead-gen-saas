"""Clean up duplicate auth CSS sections from index.css"""

with open(r"d:\lead gen\frontend\src\index.css", 'r', encoding='utf-8') as f:
    content = f.read()

# Find the start of the auth section (first occurrence)
auth_start = content.find('/* ════════════════════════════════════════════════════════════\n   AUTH PAGES')
if auth_start == -1:
    auth_start = content.find('/* \u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\n   AUTH PAGES')

print(f"Auth section starts at: {auth_start}")

# Find the valid end of the new auth section (after .auth-security svg line that has #635bff)
# We want to keep everything up to and including the first '.auth-security svg { ... #635bff ... }' line
good_end_marker = '.auth-security svg { width: 12px; height: 12px; color: #635bff; }'
good_end_pos = content.find(good_end_marker)

if good_end_pos != -1:
    # Include the line and the newline after it
    good_end_pos = good_end_pos + len(good_end_marker) + 2  # +2 for \r\n
    print(f"Good end at: {good_end_pos}")
    
    # Keep everything before auth section start + the new auth section up to good_end
    before_auth = content[:auth_start]
    new_auth = content[auth_start:good_end_pos]
    
    new_content = before_auth + new_auth + '\n'
    
    with open(r"d:\lead gen\frontend\src\index.css", 'w', encoding='utf-8') as f:
        f.write(new_content)
    
    print(f"Done! File now has {len(new_content.splitlines())} lines")
    print("Last 5 lines:")
    for line in new_content.splitlines()[-5:]:
        print(repr(line))
else:
    print("ERROR: Could not find good end marker!")
    print("Looking for:", repr(good_end_marker))
