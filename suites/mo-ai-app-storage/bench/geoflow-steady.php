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
if ($argv[1] === 'init') {
    $migration = require $batch.'/php-geoflow/vendor/laravel/ai/database/migrations/2026_01_11_000001_create_agent_conversations_table.php';
    $migration->up();
    Schema::table('agent_conversations', function (Blueprint $table): void {
        $table->timestamp('archived_at')->nullable();
    });
    exit(0);
}
while (($line = fgets(STDIN)) !== false) {
    [$seq,$op,$id]=json_decode($line,true,flags: JSON_THROW_ON_ERROR);
    $admin=new Admin();$admin->setAttribute('id', $id+2);
    $content='本地摘要 '.$id.' 🪶';
    try {
        if ($op === 'write') {
            $thread=$repo->create($admin,$content);
            $repo->append($thread,'assistant',$content,['source'=>'local'],['tokens'=>3]);
        } else {
            $thread=$repo->listForAdmin($admin)->sole();
            $found=$repo->findForAdmin($admin,$thread->getKey());
            $message=$found->messages()->sole();
            if ($found->title !== $content || $message->content !== $content || $message->usage !== ['tokens'=>3]) throw new RuntimeException('Recovered conversation diverged');
        }
        $reply=[$seq,true];
    } catch (Throwable $e) {$reply=[$seq,false,$e->getMessage()];}
    echo 'MO_BENCH '.json_encode($reply,JSON_THROW_ON_ERROR).PHP_EOL;
    fflush(STDOUT);
}
