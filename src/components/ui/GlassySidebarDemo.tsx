/**
 * Glassmorphism Sidebar Demo for WMS
 * 
 * Demonstrates the GlassySidebar component integration
 * with the WMS navigation structure.
 */
import React, { useState } from 'react';
import { GlassySidebar } from './GlassySidebar';

const navigationItems = [
  {
    label: 'Home',
    href: '/',
    icon: 'M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2m4 4l9 9m0-9l-9 9',
  },
  {
    type: 'submenu',
    label: 'Inbound',
    icon: 'M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2m4 4l9 9m0-9l-9 9',
    items: [
      { label: 'Purchase Orders', href: '/inbound/po' },
      { label: 'ASN', href: '/inbound/asn' },
      { label: 'Receive', href: '/inbound/receive' },
    ],
  },
  {
    type: 'submenu',
    label: 'Outbound',
    icon: 'M14.752 11.168h-4.253a2.213 2.213 0 0 1-1.977-1.826l-1.528-5.08a2.213 2.213 0 0 0-2.192.538h-4.253a2.213 2.213 0 0 1-1.977-1.826l1.528-5.08a2.213 2.213 0 0 0-.532-2.192H5.75a2.213 2.213 0 0 1-.532-2.192l1.528-5.08a2.213 2.213 0 0 0-.532-2.192H.75A2.213 2.213 0 0 1 .537 5.75H2.33l1.528-5.08a2.213 2.213 0 0 0-.532-2.192H.5a2.213 2.213 0 0 1-2.192-.532l1.528-5.08a2.213 2.213 0 0 0-.532-2.192H.25A2.213 2.213 0 0 1 .027.05l1.528-5.08a2.213 2.213 0 0 0-.532-2.192H1.5A2.213 2.213 0 0 1 1.5 4.5h4.253a2.213 2.213 0 0 1 1.977 1.826l1.528 5.08a2.213 2.213 0 0 0 .532 2.192H5.75a2.213 2.213 0 0 0 .532 2.192l-1.528 5.08a2.213 2.213 0 0 0 .532 2.192H21.25a2.213 2.213 0 0 0 2.192-.532l-1.528-5.08a2.213 2.213 0 0 0-.532-2.192H17.5a2.213 2.213 0 0 0-.532-2.192l-1.528 5.08a2.213 2.213 0 0 0 .532 2.192H13.5a2.213 2.213 0 0 0 .532 2.192l1.528 5.08z',
  },
  {
    label: 'Inventory',
    href: '/inventory',
    icon: 'M12 6.252a5.75 5.75 0 1 1 0 11.5 5.75 5.75 0 0 1 0-11.5zm0 0a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7z',
  },
  {
    type: 'submenu',
    label: 'Reports',
    icon: 'M12 6.252a5.75 5.75 0 1 1 0 11.5 5.75 5.75 0 0 1 0-11.5zm0 0a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7zm0-7a1 1 0 012 0v4a1 1 0 1 0-2 0V4.5a1 1 0 0 0-2 0zm-6 5.5a1 1 0 002 0v3a1 1 0 1 0-2 0v-3zm6-4.25a1 1 0 00-2 0v2.5a1 1 0 1 0 2 0v-2.5z',
  },
];

export const GlassySidebarDemo: React.FC = () => {
  const [isSidebarOpen, setIsSidebarOpen] = useState(true);
  const [isCollapsed, setIsCollapsed] = useState(false);

  return (
    <div className="min-h-screen bg-gray-900 text-white">
      {/* Page wrapper */}
      <div className="ml-64 transition-all duration-300 ease-out">
        {/* Header with mobile toggle */}
        <header className="flex items-center justify-between p-4 border-b border-white/5 bg-gray-900">
          <h2 className="text-xl font-semibold">Warehouse Management System</h2>
          <button
            onClick={() => setIsSidebarOpen(!isSidebarOpen)}
            className="p-2 rounded-md hover:bg-white/10 transition-colors"
            aria-label="Toggle sidebar"
          >
            {isSidebarOpen ? '☰' : '✕'}
          </button>
          <button
            onClick={() => setIsCollapsed(!isCollapsed)}
            className="p-2 rounded-md hover:bg-white/10 transition-colors ml-4 d-none sm:block"
            aria-label="Collapse sidebar"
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
                d={isCollapsed ? 'M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2v-1M6 6h12a2 2 0 002-2V6a2 2 0 00-2-2H6a2 2 0 00-2 2v12a2 2 0 002 2z' : 'M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2m4 4l9 9m0-9l-9 9'}
              />
            </svg>
          </button>
        </header>

        {/* Main content */}
        <main className="p-6 flex-1 overflow-auto">
          <h3 className="mb-4 text-lg font-medium">Dashboard</h3>
          <p className="text-gray-300">
            This is the main content area. The sidebar can be toggled
            collapsed/expanded on desktop and shown/hidden on mobile.
          </p>
        </main>
      </div>

      {/* Glassy sidebar component */}
      <GlassySidebar
        isOpen={isSidebarOpen}
        onToggle={setIsSidebarOpen}
        collapsed={isCollapsed}
        onCollapse={setIsCollapsed}
        menuItems={navigationItems}
      />
    </div>
  );
};