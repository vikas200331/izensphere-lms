export interface LMSLiveClass {
	creation: string
	name: string
	modified: string
	owner: string
	modified_by: string
	docstatus: 0 | 1 | 2
	parent?: string
	parentfield?: string
	parenttype?: string
	idx?: number
	/**	Title : Data	*/
	title: string
	/**	Description : Text	*/
	description?: string
	/**	Date : Date	*/
	date: string
	/**	Duration : Int	*/
	duration: number
	/**	Timezone : Data	*/
	timezone: string
	/**	Host : Link - User	*/
	host: string
	/**	Start URL : Small Text	*/
	start_url?: string
	/**	Join URL : Small Text	*/
	join_url?: string
	/**	Password : Password	*/
	password?: string
	/**	Time : Time	*/
	time: string
	/**	Batch : Link - LMS Batch	*/
	batch_name?: string
	/**	Auto Recording : Select	*/
	auto_recording?: 'No Recording' | 'Local' | 'Cloud'
	/**	Event : Link - Event	*/
	event?: string
	/**	Conferencing Provider : Select	*/
	conferencing_provider?: 'Zoom' | 'Google Meet'
	/**	Zoom Account : Link - LMS Zoom Settings	*/
	zoom_account?: string
	/**	Google Meet Account : Link - LMS Google Meet Settings	*/
	google_meet_account?: string
	/**	Meeting ID : Data	*/
	meeting_id?: string
	/**	Attendees : Int	*/
	attendees?: number
	/**	UUID : Data	*/
	uuid?: string
	/**	Status : Select	*/
	status?: 'Scheduled' | 'Cancelled'
	/**	Repeat : Select	*/
	repeat_frequency?: 'Does not repeat' | 'Daily' | 'Weekly' | 'Biweekly' | 'Monthly' | 'Custom'
	/**	Repeat Every : Int	*/
	recurrence_interval?: number
	/**	Recurrence Unit : Select	*/
	recurrence_unit?: 'Day' | 'Week' | 'Month'
	/**	Weekdays : Data	*/
	recurrence_weekdays?: string
	/**	Ends : Select	*/
	recurrence_end_type?: 'On Date' | 'After Occurrences'
	/**	End Date : Date	*/
	recurrence_end_date?: string
	/**	Number of Occurrences : Int	*/
	recurrence_count?: number
	/**	Recurrence Group : Data	*/
	recurrence_group?: string
	/**	Occurrence Index : Int	*/
	occurrence_index?: number
	/**	Submission Token : Data	*/
	submission_token?: string
}
