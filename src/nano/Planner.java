package nano;

// One scratch space per inference thread. All world queries, candidate
// construction and action application stay on the server thread.
final class Planner {
    static final class Input {
        final float[] obs=new float[128];
        final float[][] actions=new float[5][16];
        final double[] bases=new double[5];
        int count,depth,reflex;
        float yaw,curiosity;
        double aversion;

        // The producer may reuse its own buffers immediately after this copy.
        void copyFrom(Input src) {
            count=src.count;depth=src.depth;reflex=src.reflex;
            yaw=src.yaw;curiosity=src.curiosity;aversion=src.aversion;
            System.arraycopy(src.obs,0,obs,0,obs.length);
            System.arraycopy(src.bases,0,bases,0,count);
            for(int i=0;i<count;i++)
                System.arraycopy(src.actions[i],0,actions[i],0,actions[i].length);
        }
    }
    private static final class Option {
        final float[] latent=new float[32];
        double score;
        int index;
        void save(int index,double score,float[] prediction) {
            this.index=index;this.score=score;
            System.arraycopy(prediction,0,latent,0,latent.length);
        }
    }
    private final Model.State state=new Model.State();
    private final float[] future=new float[16];
    private final Option first=new Option(),second=new Option();
    float risk;

    private static double utility(Model model,Input in,float[] z) {
        return (.35+.20*in.curiosity)*model.space(z)-in.aversion*model.risk(z);
    }
    private void roll(Model model,Input in,Option option) {
        if(in.depth==1 || option.score==Double.NEGATIVE_INFINITY)return;
        float[] action=in.actions[option.index];
        System.arraycopy(action,0,future,0,future.length);
        future[4]=future[7]=future[8]=future[10]=future[12]=0;
        float yaw=in.yaw+action[7]*180;
        future[14]=(float)Math.sin(Math.toRadians(yaw));
        future[15]=(float)Math.cos(Math.toRadians(yaw));
        double base=in.bases[option.index];
        double sum=option.score-base,weight=1,scale=1;
        for(int h=1;h<in.depth;h++) {
            weight*=.65;
            model.step(state,h==1?option.latent:state.prediction,future);
            sum+=weight*utility(model,in,state.prediction);
            scale+=weight;
        }
        option.score=base+sum/scale;
    }
    int choose(Model model,Input in) {
        risk=0;
        if(model==null)return in.reflex;
        if(!model.scored){
            model.predict(state,in.obs,in.actions[in.reflex]);
            return in.reflex;
        }
        model.encode(state,in.obs);
        model.prepareChoices(state);
        Option best=first,runner=second;
        best.score=runner.score=Double.NEGATIVE_INFINITY;
        // Strict comparisons preserve candidate order on ties.
        for(int i=0;i<in.count;i++){
            model.stepChoice(state,in.actions[i]);
            double value=in.bases[i]+utility(model,in,state.prediction);
            if(value>best.score){
                Option swap=runner;runner=best;best=swap;
                best.save(i,value,state.prediction);
            }else if(value>runner.score){
                runner.save(i,value,state.prediction);
            }
        }
        if(best.score==Double.NEGATIVE_INFINITY)return in.reflex;
        roll(model,in,best);
        roll(model,in,runner);
        if(runner.score>best.score)best=runner;
        // Report the risk of the immediate action, even for multi-step plans.
        risk=model.risk(best.latent);
        return best.index;
    }
}
