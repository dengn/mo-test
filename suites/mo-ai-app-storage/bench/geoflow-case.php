<?php

use App\Models\Admin;
use App\Services\AiWorkspace\AiConversationRepository;
use Illuminate\Config\Repository;
use Illuminate\Database\DatabaseServiceProvider;
use Illuminate\Database\Eloquent\ModelNotFoundException;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Foundation\Application;
use Illuminate\Support\Facades\Facade;
use Illuminate\Support\Facades\Schema;

$batch = dirname(__DIR__);
require $batch.'/php-geoflow/vendor/autoload.php';
$app = new Application($batch.'/sources/geoflow');
$app->instance('config', new Repository(['database' => require $app->basePath('config/database.php')]));
$app->register(DatabaseServiceProvider::class);
Facade::setFacadeApplication($app);
$app->boot();

$repo = new AiConversationRepository();
$alice = new Admin();
$alice->setAttribute('id', 1);
$bob = new Admin();
$bob->setAttribute('id', 2);
$receipt = getenv('GEOFLOW_RECEIPT');
$checkpoint = $receipt.'.ids';

if ($argv[1] === 'warm') {
    $migration = require $batch.'/php-geoflow/vendor/laravel/ai/database/migrations/2026_01_11_000001_create_agent_conversations_table.php';
    $migration->up();
    Schema::table('agent_conversations', function (Blueprint $table): void {
        $table->timestamp('archived_at')->nullable();
    });
    $conversation = $repo->create($alice, '初稿');
    $repo->append($conversation, 'user', '生成一段本地摘要');
    $repo->append($conversation, 'assistant', '已完成 🪶', ['source' => 'local'], ['tokens' => 17]);
    $repo->rename($alice, $conversation->getKey(), '归档前摘要');
    $old = $repo->create($alice, '已归档');
    $repo->archive($alice, $old->getKey());
    $repo->create($bob, '其他用户');
    file_put_contents($checkpoint, json_encode([$conversation->getKey(), $old->getKey()], JSON_THROW_ON_ERROR));
} else {
    [$active, $archived] = json_decode(file_get_contents($checkpoint), true, flags: JSON_THROW_ON_ERROR);
    $visible = $repo->findForAdmin($alice, $active);
    $messages = $visible->messages()->orderBy('id')->get();
    try {
        $repo->findForAdmin($bob, $active);
        throw new RuntimeException('Cross-owner access');
    } catch (ModelNotFoundException $expected) {}
    $state = [
        'alice' => $repo->listForAdmin($alice)->pluck('title')->all(),
        'bob' => $repo->listForAdmin($bob)->pluck('title')->all(),
        'archived' => $repo->findForAdmin($alice, $archived, true)->archived_at !== null,
        'messages' => $messages->map(fn ($m) => [$m->role, $m->content, $m->meta, $m->usage])->all(),
    ];
    $expected = ['alice' => ['归档前摘要'], 'bob' => ['其他用户'], 'archived' => true,
        'messages' => [['user', '生成一段本地摘要', [], []], ['assistant', '已完成 🪶', ['source' => 'local'], ['tokens' => 17]]]];
    if ($state !== $expected) {
        throw new RuntimeException(json_encode($state, JSON_UNESCAPED_UNICODE));
    }
    file_put_contents($receipt, json_encode($state, JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE));
}
