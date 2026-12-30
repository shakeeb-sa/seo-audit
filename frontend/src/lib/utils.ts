
/**
 * SEO Auditor - Shared UI Utilities
 *
 * Centralized utility functions used by the React dashboard.
 *
 * Responsibilities:
 * - Merge conditional CSS class names.
 * - Resolve conflicting Tailwind CSS utility classes.
 *
 * This utility is compatible with:
 * - React 19
 * - TypeScript 5
 * - Tailwind CSS 4
 * - clsx
 * - tailwind-merge
 */

import { clsx, type ClassValue } from 'clsx';
import { twMerge } from 'tailwind-merge';

/**
 * Combines conditional class names and removes conflicting
 * Tailwind CSS classes.
 *
 * Examples:
 *
 * cn('p-2', 'text-sm')
 * Result: 'p-2 text-sm'
 *
 * cn('p-2', 'p-4')
 * Result: 'p-4'
 *
 * cn('text-red-500', isActive && 'font-bold')
 * Includes font-bold only when isActive is true.
 *
 * cn('bg-white', {
 *   'opacity-50': isDisabled,
 * })
 * Supports conditional object-based classes.
 *
 * @param inputs - Class names, conditional values or class objects.
 * @returns A merged CSS class-name string.
 */
export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}
