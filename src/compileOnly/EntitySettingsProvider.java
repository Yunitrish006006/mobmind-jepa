// Compile-time signatures only. Never package these classes. The optional
// totem:entity_settings_v1 entrypoint is instantiated exclusively by TotemCore.
package dev.totem.core.api.v1.settings;

import java.util.List;
import java.util.Set;
import net.minecraft.server.level.ServerPlayer;

public interface EntitySettingsProvider {
    enum Mode { ALL, CUSTOM, NONE }
    enum Group { ANIMALS, MONSTERS, AQUATIC, OTHER }
    enum Lock { OPEN, ECOLOGY_DISABLED, UNAVAILABLE }
    record Row(String entity, Group group, Lock lock, boolean selected, boolean defaultSelected, int managed) {}
    record Page(String id, Mode mode, List<Row> rows) {}
    String id();
    Page read(ServerPlayer player);
    boolean apply(ServerPlayer player, Mode mode, Set<String> selected);
}
