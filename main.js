document.addEventListener('DOMContentLoaded', () => {
    // Add simple interaction effects or validate forms here if needed
    const forms = document.querySelectorAll('form');
    
    forms.forEach(form => {
        form.addEventListener('submit', function() {
            const btn = this.querySelector('button[type="submit"]');
            if (btn) {
                const originalText = btn.innerHTML;
                btn.innerHTML = '<span>Processing...</span><div class="loader"></div>';
                btn.disabled = true;
                
                // Since this is standard form submission, the page will reload
            }
        });
    });

    // Auto dismiss flash messages after 5 seconds
    const flashMessages = document.querySelectorAll('.flash-message');
    if (flashMessages.length > 0) {
        setTimeout(() => {
            flashMessages.forEach(msg => {
                msg.style.opacity = '0';
                msg.style.transform = 'translateY(-10px)';
                msg.style.transition = 'all 0.3s ease';
                setTimeout(() => msg.remove(), 300);
            });
        }, 5000);
    }
});
