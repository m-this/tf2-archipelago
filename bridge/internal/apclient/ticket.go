package apclient

// TicketImportance is mission_ticket_importance, the key of the apworld's
// RewardImportance choice. An apworld older than the option sends nothing,
// and that run played as progression.
type TicketImportance string

const (
	// TicketsProgression puts a ticket in the pool for every mission but the
	// start one, and a mission cannot be deployed to without its ticket.
	TicketsProgression TicketImportance = "progression"
	// TicketsUseful puts the same tickets in the pool, but they gate nothing.
	TicketsUseful TicketImportance = "useful"
	// TicketsDisabled starts the run holding every drawn mission's ticket and
	// puts none in the pool.
	TicketsDisabled TicketImportance = "disabled"
)

func (t TicketImportance) known() bool {
	switch t {
	case "", TicketsProgression, TicketsUseful, TicketsDisabled:
		return true
	default:
		return false
	}
}

// OpensEveryMission says whether every drawn mission is open from the start,
// whatever tickets have arrived so far.
func (t TicketImportance) OpensEveryMission() bool {
	return t == TicketsUseful || t == TicketsDisabled
}
