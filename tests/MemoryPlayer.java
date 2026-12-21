package bench;

import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerLifecycleEvents;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.server.level.ServerLevel;

// Only packaged into the disposable load lab's separate test mod.
public final class MemoryPlayer implements DedicatedServerModInitializer {
    @Override public void onInitializeServer() {
        ServerLifecycleEvents.SERVER_STARTED.register(server -> {
            new GameTestHelper(null) {
                @Override public ServerLevel getLevel() { return server.overworld(); }
            }.makeMockServerPlayerInLevel();
        });
    }
}
