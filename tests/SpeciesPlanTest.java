package nano;

import java.io.IOException;
import java.lang.reflect.ParameterizedType;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Locale;
import java.util.Set;
import java.util.TreeSet;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.entity.Mob;

public class SpeciesPlanTest {
    // Inspect field declarations only. Reading the values would bootstrap Minecraft.
    private static Set<String> mobs(){
        Set<String> ids=new TreeSet<>();
        for(var field:EntityTypes.class.getFields()){
            if(field.getType()==EntityType.class && field.getGenericType() instanceof ParameterizedType type
                    && type.getActualTypeArguments()[0] instanceof Class<?> entity && Mob.class.isAssignableFrom(entity))
                ids.add(field.getName().toLowerCase(Locale.ROOT));
        }
        assert ids.size()==91 : "Expected 91 Mob types for Minecraft 26.4, found "+ids.size();
        return ids;
    }

    private static Set<String> managed(){
        Set<String> ids=new TreeSet<>();
        for(var field:Species.class.getDeclaredFields())
            if(field.isEnumConstant())ids.add(field.getName().toLowerCase(Locale.ROOT));
        return ids;
    }

    public static void main(String[] args) throws IOException {
        Path plan=Path.of(args.length==0 ? "docs/species.md" : args[0]);
        Set<String> mobs=mobs(),managed=managed(),seen=new TreeSet<>();
        assert mobs.containsAll(managed) : "Species contains a non-Mob ID in "+managed;
        int number=0;
        for(String line:Files.readAllLines(plan)){
            number++;
            line=line.strip();
            if(!line.startsWith("|") || !line.substring(1).stripLeading().startsWith("`"))continue;
            String where=plan+":"+number+" ";
            String[] cells=line.split("\\|",-1);
            assert cells.length==9 && cells[8].isEmpty() : where+"expected seven columns";
            for(int i=1;i<=7;i++){
                cells[i]=cells[i].strip();
                assert !cells[i].isEmpty() : where+"empty column "+i;
            }
            assert cells[1].matches("`[a-z0-9_]+`") : where+"invalid Mob ID "+cells[1];
            String id=cells[1].substring(1,cells[1].length()-1);
            assert mobs.contains(id) : where+"unknown Mob "+id;
            if(!seen.add(id))throw new AssertionError(where+"duplicate Mob "+id);
            String status=cells[3];
            assert Set.of("已接管","待接管","保留原版").contains(status) : where+"invalid status "+status;
            assert managed.contains(id)==status.equals("已接管") : where+id+" status disagrees with nano.Species";
        }
        mobs.removeAll(seen);
        assert mobs.isEmpty() : plan+" missing Mobs "+mobs;
        System.out.println("Species plan OK ("+seen.size()+" Mobs, "+managed.size()+" managed)");
    }
}
