document.addEventListener('DOMContentLoaded', function() {
    // Search functionality for products
    const searchProducts = document.getElementById('searchProducts');
    const stockFilter = document.getElementById('stockFilter');
    const productsTableBody = document.getElementById('productsTableBody');

    if (searchProducts && stockFilter && productsTableBody) {
        const filterProducts = () => {
            const searchTerm = searchProducts.value.toLowerCase();
            const stockStatus = stockFilter.value;
            
            Array.from(productsTableBody.getElementsByTagName('tr')).forEach(row => {
                const productName = row.querySelector('td span').textContent.toLowerCase();
                const inStock = row.querySelector('.status-badge').textContent.includes('In Stock');
                
                const matchesSearch = productName.includes(searchTerm);
                const matchesStock = stockStatus === 'all' || 
                                   (stockStatus === 'in' && inStock) || 
                                   (stockStatus === 'out' && !inStock);
                
                row.style.display = matchesSearch && matchesStock ? '' : 'none';
            });
        };

        searchProducts.addEventListener('input', filterProducts);
        stockFilter.addEventListener('change', filterProducts);
    }

    // Search functionality for orders
    const searchOrders = document.getElementById('searchOrders');
    const statusFilter = document.getElementById('statusFilter');
    const ordersTableBody = document.getElementById('ordersTableBody');

    if (searchOrders && statusFilter && ordersTableBody) {
        const filterOrders = () => {
            const searchTerm = searchOrders.value.toLowerCase();
            const status = statusFilter.value;
            
            Array.from(ordersTableBody.getElementsByTagName('tr')).forEach(row => {
                const customerName = row.querySelector('td span').textContent.toLowerCase();
                const orderStatus = row.querySelector('.status-badge').textContent.toLowerCase();
                
                const matchesSearch = customerName.includes(searchTerm);
                const matchesStatus = status === 'all' || orderStatus === status;
                
                row.style.display = matchesSearch && matchesStatus ? '' : 'none';
            });
        };

        searchOrders.addEventListener('input', filterOrders);
        statusFilter.addEventListener('change', filterOrders);
    }

    // Update order status functionality
    window.updateOrderStatus = function(orderId) {
        const select = document.querySelector(`select[data-order-id="${orderId}"]`);
        const newStatus = select.value;
        
        fetch('/update-order-status', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({
                orderId: orderId,
                status: newStatus
            })
        })
        .then(response => response.json())
        .then(data => {
            if (data.success) {
                // Update the status badge
                const statusBadge = select.closest('tr').querySelector('.status-badge');
                statusBadge.className = `status-badge status-${newStatus}`;
                statusBadge.textContent = newStatus;
                
                // Show success message
                alert('Order status updated successfully!');
            } else {
                alert('Failed to update order status. Please try again.');
            }
        })
        .catch(error => {
            console.error('Error:', error);
            alert('An error occurred while updating the order status.');
        });
    };

    // Product editing functionality
    window.editProduct = function(productId) {
        window.location.href = `/edit-product/${productId}`;
    };

    // Add new product functionality
    window.addNewProduct = function() {
        window.location.href = '/add-product';
    };

    // Pagination functionality
    function setupPagination(tableId, paginationId, itemsPerPage = 10) {
        const table = document.getElementById(tableId);
        const pagination = document.getElementById(paginationId);
        
        if (!table || !pagination) return;

        const rows = Array.from(table.getElementsByTagName('tr')).slice(1); // Skip header row
        const pageCount = Math.ceil(rows.length / itemsPerPage);
        let currentPage = 1;

        function showPage(page) {
            const start = (page - 1) * itemsPerPage;
            const end = start + itemsPerPage;

            rows.forEach((row, index) => {
                row.style.display = (index >= start && index < end) ? '' : 'none';
            });
        }

        function updatePagination() {
            pagination.innerHTML = '';
            
            // Previous button
            if (pageCount > 1) {
                const prevButton = document.createElement('button');
                prevButton.className = 'pagination-btn';
                prevButton.textContent = '←';
                prevButton.disabled = currentPage === 1;
                prevButton.addEventListener('click', () => {
                    if (currentPage > 1) {
                        currentPage--;
                        showPage(currentPage);
                        updatePagination();
                    }
                });
                pagination.appendChild(prevButton);
            }

            // Page numbers
            for (let i = 1; i <= pageCount; i++) {
                const button = document.createElement('button');
                button.className = `pagination-btn ${i === currentPage ? 'active' : ''}`;
                button.textContent = i;
                button.addEventListener('click', () => {
                    currentPage = i;
                    showPage(currentPage);
                    updatePagination();
                });
                pagination.appendChild(button);
            }

            // Next button
            if (pageCount > 1) {
                const nextButton = document.createElement('button');
                nextButton.className = 'pagination-btn';
                nextButton.textContent = '→';
                nextButton.disabled = currentPage === pageCount;
                nextButton.addEventListener('click', () => {
                    if (currentPage < pageCount) {
                        currentPage++;
                        showPage(currentPage);
                        updatePagination();
                    }
                });
                pagination.appendChild(nextButton);
            }
        }

        showPage(1);
        updatePagination();
    }

    // Initialize pagination for both tables
    setupPagination('productsTableBody', 'productsPagination');
    setupPagination('ordersTableBody', 'ordersPagination');
});
function toggleDropdown(productId) {
    // Close all other dropdowns first
    const allDropdowns = document.querySelectorAll('.dropdown-content');
    allDropdowns.forEach(dropdown => {
        if (dropdown.id !== `dropdown-${productId}`) {
            dropdown.classList.remove('show');
        }
    });

    // Toggle the clicked dropdown
    const dropdown = document.getElementById(`dropdown-${productId}`);
    dropdown.classList.toggle('show');

    // Handle overlay
    const overlay = document.querySelector('.overlay') || createOverlay();
    overlay.classList.toggle('show');

    // Close dropdown when clicking outside
    overlay.onclick = function() {
        dropdown.classList.remove('show');
        overlay.classList.remove('show');
    };
}

function createOverlay() {
    const overlay = document.createElement('div');
    overlay.className = 'overlay';
    document.body.appendChild(overlay);
    return overlay;
}

// Close dropdowns when clicking outside
document.addEventListener('click', function(event) {
    if (!event.target.closest('.menu-dropdown')) {
        const dropdowns = document.querySelectorAll('.dropdown-content');
        dropdowns.forEach(dropdown => dropdown.classList.remove('show'));
        const overlay = document.querySelector('.overlay');
        if (overlay) overlay.classList.remove('show');
    }
});