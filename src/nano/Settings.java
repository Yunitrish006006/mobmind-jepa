package nano;

import com.google.gson.*;
import java.io.IOException;
import java.nio.file.*;
import java.util.*;

record Settings(Mode mode,Set<Species> species,int chance,Scheduler.Profile profile,int budget,
                Integer workers,int limit,Places.Mode memory) {
    Settings(Mode mode,Set<Species> species,int chance){
        this(mode,species,chance,Scheduler.Profile.AUTO,Scheduler.DEFAULT_BUDGET,null,Inference.DEFAULT_LIMIT,Places.Mode.OFF);
    }
    Settings performance(Scheduler.Profile next,int budget){return new Settings(mode,species,chance,next,budget,workers,limit,memory);}
    Settings pool(Integer count,int limit){return new Settings(mode,species,chance,profile,budget,count,limit,memory);}
    Settings mode(Mode next){return selection(next,species);}
    Settings selection(Mode next,Set<Species> selected){return new Settings(next,selected,chance,profile,budget,workers,limit,memory);}
    Settings chance(int next){return new Settings(mode,species,next,profile,budget,workers,limit,memory);}
    Settings memory(Places.Mode value){return new Settings(mode,species,chance,profile,budget,workers,limit,value);}
    int poolSize(){
        return workers==null?Math.clamp(Runtime.getRuntime().availableProcessors()/2,1,4):workers;
    }
    enum Mode { TEST, HYBRID, FULL }
    static final Path FILE=Path.of("jepa","settings.json");
    private static final Gson JSON=new GsonBuilder().setPrettyPrinting().create();
    Settings {
        Objects.requireNonNull(mode);
        if(memory==null)memory=Places.Mode.OFF;
        if(profile==null)profile=Scheduler.Profile.AUTO;
        if(budget==0)budget=Scheduler.DEFAULT_BUDGET;
        if(budget<1 || budget>Scheduler.MAX_BUDGET)throw new IllegalArgumentException("invalid decision budget");
        // Absent workers selects auto, explicit zero preserves synchronous inference.
        if(workers!=null && (workers<0 || workers>Inference.MAX_WORKERS))
            throw new IllegalArgumentException("invalid worker count");
        if(limit==0)limit=Inference.DEFAULT_LIMIT;
        if(limit<1 || limit>Inference.MAX_LIMIT)throw new IllegalArgumentException("invalid inference limit");
        species=Set.copyOf(species);
        if(chance<0 || chance>100)throw new IllegalArgumentException("chance must be 0..100");
    }
    boolean enabled(Species kind){
        return mode==Mode.FULL || (mode==Mode.HYBRID && species.contains(kind));
    }
    static Set<Species> defaults(){return EnumSet.of(Species.COW,Species.WOLF,Species.VILLAGER);}
    static Settings read() throws IOException {
        if(Files.exists(FILE))return Objects.requireNonNull(JSON.fromJson(Files.readString(FILE),Settings.class));
        var settings=new Settings(Mode.FULL,defaults(),30);
        settings.write();return settings;
    }
    void write() throws IOException {
        Files.createDirectories(FILE.getParent());
        var temp=FILE.resolveSibling("settings.json.tmp");
        Files.writeString(temp,JSON.toJson(this)+"\n");
        Files.move(temp,FILE,StandardCopyOption.ATOMIC_MOVE,StandardCopyOption.REPLACE_EXISTING);
    }
}
