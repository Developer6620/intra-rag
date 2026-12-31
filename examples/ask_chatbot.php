<?php
// Calls the chatbot service from plain PHP. Works with XAMPP.
//
// Test it in PowerShell:
//   $env:CHATBOT_KEY = "the key from the Share tab"
//   C:\xampp\php\php.exe examples\ask_chatbot.php "How many orders did we get last month?"

function ask_chatbot(string $question): array
{
    $url = getenv('CHATBOT_URL') ?: 'http://127.0.0.1:8001';
    $request = curl_init($url . '/v1/chat');
    curl_setopt_array($request, [
        CURLOPT_POST => true,
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_TIMEOUT => 300, // Gemma is slow on a laptop
        CURLOPT_HTTPHEADER => [
            'Content-Type: application/json',
            'X-API-Key: ' . getenv('CHATBOT_KEY'),
        ],
        CURLOPT_POSTFIELDS => json_encode(['message' => $question]),
    ]);
    $body = curl_exec($request);
    $status = curl_getinfo($request, CURLINFO_RESPONSE_CODE);

    if ($body === false) {
        throw new RuntimeException('The chatbot service cannot be reached: ' . curl_error($request));
    }
    $data = json_decode($body, true);
    if ($status !== 200) {
        $detail = $data['detail'] ?? 'Unknown error';
        throw new RuntimeException("Chatbot error $status: " . (is_string($detail) ? $detail : json_encode($detail)));
    }
    return $data;
}

if (PHP_SAPI === 'cli' && realpath($argv[0]) === __FILE__) {
    try {
        $reply = ask_chatbot($argv[1] ?? 'How many leave days do interns get?');
        echo $reply['answer'], "\nSource: ", $reply['source'], "\n";
    } catch (RuntimeException $error) {
        fwrite(STDERR, $error->getMessage() . "\n");
        exit(1);
    }
}
