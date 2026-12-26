package nano;

public final class HuntSearchTest {
    private static float[] corner(){
        var obs=new float[128];
        obs[40]=obs[72]=.5f;
        obs[56]=.08f;obs[58]=1;
        return obs;
    }

    public static void main(String[] args){
        assert HuntSearch.ENABLED=="on".equals(System.getProperty("jepa.huntSearch"));
        var search=new HuntSearch();
        float[] obs=corner();
        for(float yaw:new float[]{0,90,179,-179,810}){
            assert search.move(true,obs,yaw,0,0);
            assert search.heading()==yaw+60;
            float[] clear=new float[128];
            clear[56]=.5f;
            float next=(float)Math.IEEEremainder(yaw+60,360);
            double dx=-Math.cos(Math.toRadians(yaw)),dz=-Math.sin(Math.toRadians(yaw));
            assert search.move(true,clear,next,.6*dx,.6*dz);
            assert search.move(true,clear,next,1.3*dx,1.3*dz) && search.heading()==yaw;
            assert search.glance()==-90;
            for(int i=0;i<5;i++){
                assert !search.move(true,obs,yaw,0,0);
                assert search.glance()==0;
            }
        }
        for(int index:new int[]{58,56,40}){
            float[] test=corner();
            test[index]=index==56?1:0;
            if(index==40)test[72]=0;
            assert !search.move(true,test,0,0,0);
        }
        obs[77]=1; // fluid to the right
        assert search.move(true,obs,0,0,0) && search.heading()==-60;
        assert !search.move(false,obs,-60,.5,0) && search.glance()==0;
        obs[44]=1; // fluid to the left
        assert !search.move(true,obs,0,0,0);
        obs=corner();
        assert search.move(true,obs,0,0,0);
        assert search.move(true,obs,-60,2,0) && search.glance()==90;
        search.reset();
        assert search.move(true,obs,0,0,0);
        assert !search.move(true,obs,-60,.1,0) && search.glance()==0;
        search.reset();
        assert search.move(true,obs,0,0,0);
        assert !search.move(true,obs,60,.1,0) && search.glance()==0;
        System.out.println("Hunt search rays, interruptions, cooldown and heading OK");
    }
}
