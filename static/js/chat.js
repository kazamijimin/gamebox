
    console.log('Initializing chat script...');
    const socket = io.connect('http://' + document.domain + ':' + location.port);
    console.log('Socket initialized:', socket);

    let recipientId = JSON.parse('{{ recipient_id|tojson }}');
    console.log('Recipient ID:', recipientId);

    // Function to add a message to the chat window
    function addMessageToChatWindow(username, message, timestamp) {
        const messageDisplay = document.getElementById('messages');
        const messageElement = document.createElement('div');
        messageElement.style.marginBottom = "10px";
        messageElement.innerHTML = `<strong>${username}:</strong> <p>${message}</p><small>${timestamp}</small>`;
        messageDisplay.appendChild(messageElement);
        messageDisplay.scrollTop = messageDisplay.scrollHeight; // Scroll to the bottom
    }

    // Send a message when the button is clicked
    document.getElementById('send-button').onclick = function() {
        const message = document.getElementById('chat-input').value;
        console.log('Message to send:', message);
        if (message.trim()) {
            const currentTime = new Date().toLocaleString();  // Current timestamp for immediate display

            // Emit the message to the server
            socket.emit('message', {
                message: message,
                room: recipientId,
                content: message,
                username: '{{ user.first_name|escape }}',
                receiver_id: recipientId
            });

            // Display the message instantly in the chat window
            addMessageToChatWindow('{{ user.first_name|escape }}', message, currentTime);

            document.getElementById('chat-input').value = ''; // Clear the input after sending
        }
    };

    // Listen for incoming messages from other users and update the chat window
    socket.on('message', function(data) {
        console.log('Received message:', data);
        if (data && data.message) {
            // Display incoming message
            addMessageToChatWindow(data.username, data.message, new Date().toLocaleString());
        } else {
            console.error('Invalid data received:', data);
        }
    });

