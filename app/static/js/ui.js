/* LaundryPak Interactive 2D/3D UI Controller */
(function () {
    'use strict';

    const prefersReducedMotion =
        window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    // 1. Scroll-Reveal Observer (fade-up + side-in transitions)
    function initScrollReveal() {
        const nodes = document.querySelectorAll('.reveal, .slide-in-left, .slide-in-right');
        if (!nodes.length) return;

        if (prefersReducedMotion || !('IntersectionObserver' in window)) {
            nodes.forEach((el) => el.classList.add('is-visible'));
            return;
        }

        const observer = new IntersectionObserver(
            (entries) => {
                entries.forEach((entry) => {
                    if (entry.isIntersecting) {
                        entry.target.classList.add('is-visible');
                        observer.unobserve(entry.target);
                    }
                });
            },
            { threshold: 0.12, rootMargin: '0px 0px -30px 0px' }
        );

        nodes.forEach((el) => observer.observe(el));
    }

    // 2. Smooth RAF Spring-Interpolated Pointer-Following Cards
    function init3DTiltCards() {
        if (prefersReducedMotion) return;
        const cards = document.querySelectorAll('[data-tilt-3d]');
        cards.forEach((card) => {
            const maxTilt = Math.min(4, parseFloat(card.getAttribute('data-tilt-max') || '2.8'));
            let targetRx = 0;
            let targetRy = 0;
            let targetLift = 0;
            let currentRx = 0;
            let currentRy = 0;
            let currentLift = 0;
            let targetX = 50;
            let targetY = 50;
            let currentX = 50;
            let currentY = 50;
            let rafId = null;

            function animate() {
                const ease = 0.14;
                currentRx += (targetRx - currentRx) * ease;
                currentRy += (targetRy - currentRy) * ease;
                currentLift += (targetLift - currentLift) * ease;
                currentX += (targetX - currentX) * 0.2;
                currentY += (targetY - currentY) * 0.2;

                card.style.transform = `perspective(1100px) rotateX(${currentRx.toFixed(2)}deg) rotateY(${currentRy.toFixed(2)}deg) translateY(${currentLift.toFixed(2)}px)`;
                card.style.setProperty('--shine-x', `${currentX.toFixed(1)}%`);
                card.style.setProperty('--shine-y', `${currentY.toFixed(1)}%`);

                const settled =
                    Math.abs(targetRx - currentRx) < 0.02 &&
                    Math.abs(targetRy - currentRy) < 0.02 &&
                    Math.abs(targetLift - currentLift) < 0.04;

                if (settled && targetLift === 0) {
                    card.style.transform = '';
                    rafId = null;
                    return;
                }
                rafId = requestAnimationFrame(animate);
            }

            function ensureRaf() {
                if (!rafId) rafId = requestAnimationFrame(animate);
            }

            card.addEventListener('mousemove', (e) => {
                const rect = card.getBoundingClientRect();
                const x = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
                const y = Math.min(1, Math.max(0, (e.clientY - rect.top) / rect.height));

                targetRy = (x - 0.5) * (maxTilt * 2);
                targetRx = (0.5 - y) * (maxTilt * 2);
                targetLift = -5;
                targetX = x * 100;
                targetY = y * 100;
                ensureRaf();
            });

            card.addEventListener('mouseleave', () => {
                targetRx = 0;
                targetRy = 0;
                targetLift = 0;
                targetX = 50;
                targetY = 50;
                ensureRaf();
            });
        });
    }

    // 3. Auto-dismiss Flash Toasts & Global Toast Helper
    function initToasts() {
        const toasts = document.querySelectorAll('[data-auto-toast]');
        toasts.forEach((toast, idx) => {
            const delay = 5000 + idx * 600;
            setTimeout(() => dismissToast(toast), delay);
        });
    }

    function dismissToast(el) {
        if (!el || !el.parentElement) return;
        el.classList.add('toast-exit');
        setTimeout(() => {
            if (el.parentElement) el.parentElement.removeChild(el);
        }, 260);
    }

    window.lpShowToast = function (message, category) {
        const container = document.getElementById('lp-toast-container');
        if (!container) return;

        const styles = {
            success: 'bg-emerald-50 border-emerald-300 text-emerald-800',
            error: 'bg-rose-50 border-rose-300 text-rose-800',
            warning: 'bg-amber-50 border-amber-300 text-amber-800',
            info: 'bg-sky-50 border-sky-300 text-sky-800',
        };
        const icons = {
            success: 'fa-check-circle text-emerald-500',
            error: 'fa-exclamation-circle text-rose-500',
            warning: 'fa-exclamation-triangle text-amber-500',
            info: 'fa-info-circle text-sky-500',
        };
        const cat = styles[category] ? category : 'info';

        const toast = document.createElement('div');
        toast.className = `toast-enter flex items-center justify-between gap-3 px-4 py-3 rounded-xl border shadow-lg ${styles[cat]}`;
        toast.innerHTML = `
            <div class="flex items-center gap-2.5 text-sm font-medium">
                <i class="fas ${icons[cat]}"></i>
                <span></span>
            </div>
            <button type="button" class="opacity-60 hover:opacity-100 text-xs" aria-label="Dismiss">
                <i class="fas fa-times"></i>
            </button>
        `;
        toast.querySelector('span').textContent = message;
        toast.querySelector('button').addEventListener('click', () => dismissToast(toast));

        container.appendChild(toast);
        setTimeout(() => dismissToast(toast), 4000);
    };

    // 4. Mobile Navbar / Admin Sidebar Toggles
    function initMenus() {
        const navToggle = document.getElementById('mobile-nav-toggle');
        const navMenu = document.getElementById('mobile-nav-menu');
        if (navToggle && navMenu) {
            navToggle.addEventListener('click', () => {
                const isHidden = navMenu.classList.contains('hidden');
                navMenu.classList.toggle('hidden', !isHidden);
                navToggle.setAttribute('aria-expanded', String(isHidden));
            });
        }

        const adminToggle = document.getElementById('admin-sidebar-toggle');
        const adminSidebar = document.getElementById('admin-sidebar');
        const adminBackdrop = document.getElementById('admin-sidebar-backdrop');
        if (adminToggle && adminSidebar) {
            const closeDrawer = () => {
                adminSidebar.classList.add('-translate-x-full');
                if (adminBackdrop) adminBackdrop.classList.add('hidden');
            };
            adminToggle.addEventListener('click', () => {
                adminSidebar.classList.toggle('-translate-x-full');
                if (adminBackdrop) adminBackdrop.classList.toggle('hidden');
            });
            if (adminBackdrop) {
                adminBackdrop.addEventListener('click', closeDrawer);
            }
        }
    }

    // 5. Submit Button Loading State
    function initFormLoadingStates() {
        document.querySelectorAll('form[data-loading-submit]').forEach((form) => {
            form.addEventListener('submit', () => {
                const btn = form.querySelector('button[type="submit"]');
                if (btn && !btn.disabled) {
                    btn.dataset.originalHtml = btn.innerHTML;
                    btn.disabled = true;
                    btn.classList.add('opacity-80', 'cursor-wait');
                    btn.innerHTML = '<i class="fas fa-circle-notch fa-spin mr-2"></i>Processing...';
                }
            });
        });
    }

    // 6. User-Controlled Before/After Photo Comparison Slider (no auto-sweep)
    function initPhotoComparisons() {
        const nodes = document.querySelectorAll('[data-photo-compare]');
        nodes.forEach((box) => {
            let currentPct = 50;
            let targetPct = 50;
            let rafId = null;

            box.style.setProperty('--split', '50%');

            function animateSplit() {
                currentPct += (targetPct - currentPct) * 0.22;
                box.style.setProperty('--split', `${currentPct.toFixed(2)}%`);
                if (Math.abs(targetPct - currentPct) < 0.08) {
                    box.style.setProperty('--split', `${targetPct.toFixed(2)}%`);
                    rafId = null;
                    return;
                }
                rafId = requestAnimationFrame(animateSplit);
            }

            function setSplitFromPointer(clientX) {
                const rect = box.getBoundingClientRect();
                if (!rect.width) return;
                const pct = ((clientX - rect.left) / rect.width) * 100;
                targetPct = Math.min(96, Math.max(4, pct));
                if (prefersReducedMotion) {
                    box.style.setProperty('--split', `${targetPct.toFixed(2)}%`);
                } else if (!rafId) {
                    rafId = requestAnimationFrame(animateSplit);
                }
            }

            box.addEventListener('pointerdown', (e) => {
                box.setPointerCapture && box.setPointerCapture(e.pointerId);
                setSplitFromPointer(e.clientX);
            });
            box.addEventListener('pointermove', (e) => {
                setSplitFromPointer(e.clientX);
            });
        });
    }

    document.addEventListener('DOMContentLoaded', () => {
        initScrollReveal();
        init3DTiltCards();
        initToasts();
        initMenus();
        initFormLoadingStates();
        initPhotoComparisons();
    });
})();
