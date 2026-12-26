/**
 * Glassmorphism Sidebar for WMS React
 * 
 * A floating, collapsible glassmorphism sidebar component
 * with smooth transitions and mobile-responsive drawer behavior.
 * 
 * Features:
 * - Glassmorphism background with backdrop-blur
 * - Fixed position with smooth width transition
 * - Collapsible to minimal width (icon-only mode)
 * - Mobile-responsive slide-in drawer
 * - Submenus with circular rotation indicators
 * - Escape key to close
 * - Accessible ARIA labels
 * 
 * MenuItem interface - simplified for WMS project
 */
export interface MenuItem {
  label: string;
  href?: string;
  icon?: string;
  items?: MenuSubItem[];
}

export interface MenuSubItem {
  label: string;
}

/**
 * GlassySidebar - A glassmorphism sidebar component for React
 * 
 * Props:
 * - isOpen: whether the sidebar is open
 * - onToggle: callback when toggle is clicked
 * - collapsed: whether sidebar is in icon-only mode
 * - onCollapse: callback when collapse state changes
 * - menuItems: array of navigation menu items
 */
export const GlassySidebar: React.FC<{
  isOpen: boolean;
  onToggle: (open: boolean) => void;
  collapsed: boolean;
  onCollapse: (collapsed: boolean) => void;
  menuItems: MenuItem[];
}> = ({
  isOpen,
  onToggle,
  collapsed,
  onCollapse,
  menuItems,
}) => {
  // Handle Escape key to close sidebar
  useEffect(() => {
    const handleEscape = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && isOpen) {
        onToggle(false);
      }
    };
    document.addEventListener('keydown', handleEscape);
    return () => document.removeEventListener('keydown', handleEscape);
  }, [isOpen, onToggle]);

  const sidebarWidth = collapsed ? 64 : 260;
  const contentStyle = {
    marginLeft: isOpen ? '260px' : '0',
    width: `calc(100vw - ${sidebarWidth}px)`,
  };

  return (
    <div
      className="fixed inset-0 z-40"
      style={{ transition: 'background-color 0.3s ease' }}
    >
      {/* Background overlay */}
      <div
        className="absolute inset-0 bg-black/40 select-none"
        onClick={() => onToggle(false)}
        aria-label="Close sidebar"
      />
      
      {/* Sidebar container */}
      <aside
        className="fixed left-0 top-0 bottom-0 transition-transform duration-300 ease-out"
        style={{ width: sidebarWidth }}
        aria-label="Main sidebar"
      >
        <div className="h-full flex flex-col p-4">
          
          {/* Brand area - always visible */}
          <header className="h-16 flex items-center justify-between mb-6">
            <h2 className="text-white text-sm font-medium">WMS</h2>
            <button
              onClick={() => onToggle(false)}
              className="p-1 rounded-md hover:bg-white/10 transition-colors"
              aria-label="Close sidebar"
            >
              <svg
                className="w-5 h-5"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M6 18L18 6M6 6l12 12"
                />
              </svg>
            </button>
          </header>

          {/* Navigation - always visible */}
          <nav className="flex-1 flex flex-col gap-1">
            {menuItems.map((item, index) => {
              if (item.items && item.items.length > 0) {
                return (
                  <div key={index} className="group">
                    <button
                      onClick={e => e.stopPropagation()}
                      className="flex items-center gap-2 px-3 py-1.5 rounded-md hover:bg-white/10 transition-colors text-sm"
                    >
                      <svg
                        className="w-4 h-4 text-white shrink-0 flex-shrink-0"
                        fill="none"
                        stroke="currentColor"
                        viewBox="0 0 24 24"
                      >
                        <path
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          strokeWidth={2}
                          d={item.icon || 'M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2m4 4l9 9m0-9l-9 9'}
                        />
                      </svg>
                      <span className="text-sm font-medium capitalize">{item.label}</span>
                      <svg
                        className="w-3 h-3 -ml-1 transition-transform group-rotate"
                        viewBox="0 0 24 24"
                        fill="currentColor"
                      >
                        <path
                          d="M5 12h14M12 5l7 7-7 7"
                        />
                      </svg>
                    </button>
                    <ul className="ml-2 pt-1 text-xs">
                      {item.items?.map((subItem, subIndex) => (
                        <li
                          key={subItem.label || subIndex}
                          className="block px-2 py-1 rounded hover:bg-white/5 transition-colors"
                        >
                          {subItem.label}
                        </li>
                      ))}
                    </ul>
                  </div>
                );
              }

              return (
                <button
                  key={item.href || index}
                  onClick={() => onToggle(false)}
                  className="flex items-center gap-2 px-3 py-1.5 rounded-md hover:bg-white/10 transition-colors text-sm"
                >
                  <svg
                    className="w-4 h-4 text-white shrink-0 flex-shrink-0"
                    fill="none"
                    stroke="currentColor"
                    viewBox="0 0 24 24"
                  >
                    <path
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      strokeWidth={2}
                      d={item.icon || 'M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2m4 4l9 9m0-9l-9 9'}
                    />
                  </svg>
                  <span className="line-clamp-1 capitalize">{item.label}</span>
                </button>
              );
            })}
          </nav>

          {/* Bottom actions */}
          <footer className="mt-auto flex flex-col gap-2 pt-4 border-t border-white/5">
            <button
              onClick={() => onToggle(false)}
              className="px-3 py-1.5 text-sm text-white/60 rounded-md hover:bg-white/10 transition-colors"
              aria-label="Close sidebar"
            >
              Cancel
            </button>
            <button
              onClick={onToggle}
              className="px-3 py-1.5 text-sm font-medium transition-colors"
            >
              {isOpen ? 'Collapse' : 'Expand'}
            </button>
          </footer>
        </div>
      </aside>

      {/* Mobile overlay */}
      {isOpen && (
        <div
          className="absolute inset-0 bg-black/40 select-none"
          onClick={() => onToggle(false)}
          aria-label="Sidebar backdrop"
        />
      )}
    </div>
  );
};